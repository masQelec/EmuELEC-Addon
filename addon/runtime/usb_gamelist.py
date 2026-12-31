"""Reconcile native EmulationStation edits with each writable USB gamelist."""

from collections import defaultdict
import hashlib
import os
from pathlib import Path
from xml.etree import ElementTree as XML

from library import (ART_FIELDS, ART_FORMATS, COUNT_FIELDS, FLAG_FIELDS, GAMELIST_LIMIT,
                         TEXT_FIELDS, art_path, file_under, gamelist_path, scrape_date)
from usb_persistence import Personal

FIELDS = ("name", *TEXT_FIELDS, *FLAG_FIELDS, *COUNT_FIELDS, "lastplayed", *ART_FIELDS)


def projected_marker(row, section):
    value = row.findtext("path", "")
    path = Path(value)
    if path.is_absolute():
        if path.parent != section:
            return None
    elif len(path.parts) != 1:
        return None
    return path.name


def read_gamelist(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(GAMELIST_LIMIT + 1)
    if len(raw) > GAMELIST_LIMIT or b"<!DOCTYPE" in raw.upper():
        raise ValueError("Gamelist USB inválido o demasiado grande")
    parser = XML.XMLParser(target=XML.TreeBuilder(insert_comments=True))
    root = XML.fromstring(raw.decode("utf-8-sig"), parser=parser)
    if root.tag != "gameList":
        raise ValueError("Gamelist USB inválido")
    return root, hashlib.sha256(raw).hexdigest()


def trusted_art(parent, value, boundary=None):
    boundary = parent if boundary is None else boundary
    path = Path(value)
    try:
        art = file_under(boundary, path) if path.is_absolute() else art_path(parent, value, boundary)
    except (ValueError, OSError):
        return None
    if art.suffix.lower() not in ART_FORMATS:
        return None
    return "./" + os.path.relpath(art, parent)


def changes(row, before, entry, parent, section, personal, boundary=None, *, history=None):
    current = {"name": entry.title, **dict(entry.metadata)}
    result = {}
    date, original_date = scrape_date(row), scrape_date(before)
    if date and date != original_date:
        if current.get("scrap", "") != original_date:
            raise ValueError("La fecha de scraping del USB cambió mientras EmulationStation estaba abierto")
        result["scrap"] = date
    for field in FIELDS:
        # Native ES omits fields reset to their defaults when it rewrites a row.
        value = row.findtext(field, "").strip()
        original = before.findtext(field, "").strip()
        if value == original:
            continue
        if current.get(field, "") != original:
            if history and field in ("playcount", "lastplayed"):
                from play_history import merged
                # Only the exact private overlay can explain this difference.
                # Preserve the normal conflict check for concurrent USB edits.
                if merged(current, history).get(field) == original:
                    continue
            raise ValueError("Los metadatos USB cambiaron mientras EmulationStation estaba abierto")
        if field in ART_FIELDS and value:
            existing = trusted_art(parent, value, boundary)
            if existing is None:
                staged = section / value
                try:
                    staged = file_under(section, staged)
                except (ValueError, OSError):
                    continue
                if staged.parent != section / "images" or staged.suffix.lower() not in ART_FORMATS:
                    continue
                value = personal.art(staged)
            else:
                value = existing
        if field == "name" and not value:
            continue
        result[field] = value[:16384 if field == "desc" else 1024]
    return result


def update(rows, directory):
    path = directory / "gamelist.xml"
    try:
        path = file_under(directory, path)
        document, previous = read_gamelist(path)
    except FileNotFoundError:
        document, previous = XML.Element("gameList"), None
    known = {}
    for row in document.findall("game"):
        try:
            file = gamelist_path(directory, row.findtext("path", "").strip())
        except (ValueError, OSError):
            continue
        known.setdefault(file, row)
    for entry, fields in rows:
        row = known.get(entry.path)
        if row is None:
            row = XML.SubElement(document, "game")
            XML.SubElement(row, "path").text = "./" + entry.path.relative_to(directory).as_posix()
        for field, value in fields.items():
            if field == "scrap":
                for node in row.findall("scrap"):
                    if node.get("name") == "ScreenScraper":
                        row.remove(node)
                XML.SubElement(row, "scrap", name="ScreenScraper", date=value)
                continue
            previous_field = row.find(field)
            if previous_field is not None:
                row.remove(previous_field)
            if value:
                XML.SubElement(row, field).text = value
    return XML.tostring(document, encoding="utf-8", xml_declaration=True), previous


def reconcile(entries, sources, runtime, credential, key_for, *, history=None, catalog_root=None):
    from persistent_library import baseline_path as projected_baseline, projection_unchanged
    writable = {source.identity: source for source in sources if not source.readonly}
    for system in sorted({entry.system for entry in entries if entry.source in writable}):
        if projection_unchanged(catalog_root, system):
            continue
        section = (catalog_root or runtime / "catalog") / system
        baseline_path = projected_baseline(runtime, system, catalog_root)
        gamelist_path = section / "gamelist.xml"
        # A published download can introduce an entirely new system after
        # this renderer started. There are no edits to reconcile for it.
        if not os.path.lexists(baseline_path) and not os.path.lexists(gamelist_path):
            continue
        document, _ = read_gamelist(gamelist_path)
        previous, _ = read_gamelist(baseline_path)
        baseline = {projected_marker(row, section): row for row in previous.findall("game")}
        projected = {projected_marker(row, section): row for row in document.findall("game")}
        per_source = defaultdict(list)
        for entry in entries:
            if entry.system != system or entry.source not in writable:
                continue
            marker = key_for(entry) + ".game"
            row, before = projected.get(marker), baseline.get(marker)
            if row is None or before is None:
                continue
            directory = writable[entry.source].system_directory(system)
            personal = Personal(credential, entry.source, system, key_for(entry))
            source = writable[entry.source]
            fields = changes(row, before, entry, directory, section, personal,
                             source.volume or source.library or source.roms,
                             history=(history or {}).get(key_for(entry)))
            if fields:
                per_source[entry.source].append((entry, fields))
        for identity, rows in per_source.items():
            directory = writable[identity].system_directory(system)
            content, previous = update(rows, directory)
            Personal(credential, identity, system, key_for(rows[0][0])).gamelist(content, previous)
