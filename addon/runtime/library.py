"""Combine existing local sources with an already verified Cloud frontend view."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
from xml.etree import ElementTree as XML

from storage import IDENTITY
from engines import SYSTEM_FORMATS as SUPPORTED

SYSTEM = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
GAMELIST_LIMIT = 16 * 1024 * 1024
TEXT_FIELDS = ("desc", "genre", "developer", "publisher", "players", "releasedate", "region", "lang",
               "sortname", "family", "rating")
ART_FIELDS = ("image", "thumbnail", "marquee", "fanart", "titleshot")
FLAG_FIELDS = ("favorite", "hidden", "kidgame")
COUNT_FIELDS = ("playcount", "gametime")
ART_FORMATS = {".png", ".jpg", ".jpeg", ".webp"}
ES_DATE = re.compile(r"[0-9]{8}T[0-9]{6}")


def scrape_date(row):
    for node in row.findall("scrap"):
        value = node.get("date", "")
        if node.get("name") == "ScreenScraper" and ES_DATE.fullmatch(value):
            return value
    return ""


@dataclass(frozen=True)
class Entry:
    key: str
    system: str
    title: str
    source: str
    path: Path
    strategy: str
    available: bool
    metadata: tuple[tuple[str, str], ...] = ()
    readonly: bool = False
    cloud_status: str = ""
    launch_key: str = ""
    native_owner: str = ""
    display_source: str = ""


def replace_game(entries, previous, replacement):
    """Apply a single authenticated logical-game change to an immutable snapshot.

    The caller proves origin/identity before calling. Reject stale or ambiguous
    revisions rather than deleting an unrelated game. No disk or renderer I/O.
    A later ES UI-thread adapter can use the same narrow before/after contract.
    """
    rows = tuple(entries)
    old = tuple(previous)
    if not isinstance(replacement, Entry) or any(not isinstance(row, Entry) for row in old):
        raise ValueError("Invalid catalog delta")
    keys = {row.key for row in old}
    if len(keys) != len(old) or len({row.key for row in rows}) != len(rows):
        raise ValueError("Ambiguous catalog delta")
    if any(row.system != replacement.system for row in old):
        raise ValueError("Cross-system catalog delta")
    by_key = {row.key: row for row in rows}
    if any(by_key.get(row.key) != row for row in old):
        raise ValueError("Stale catalog delta")
    if replacement.key in by_key and replacement.key not in keys:
        raise ValueError("Catalog delta collides with unrelated game")
    result = []
    inserted = False
    for row in rows:
        if row.key in keys:
            if not inserted:
                result.append(replacement)
                inserted = True
        else:
            result.append(row)
    if not inserted:
        result.append(replacement)
    return tuple(result)


def file_under(root, path):
    """Check links in every component and keep every dependency on the source."""
    if not path.is_relative_to(root) or ".." in path.parts:
        raise ValueError("Resource outside selected source")
    current = root
    device = root.lstat().st_dev
    for part in path.relative_to(root).parts:
        current /= part
        info = current.lstat()
        if info.st_dev != device or stat.S_ISLNK(info.st_mode):
            raise ValueError("Resource crossed a source boundary")
    if not stat.S_ISREG(current.lstat().st_mode):
        raise ValueError("Resource is not a regular file")
    return current


def references(source, path):
    boundary = source.library if source.library is not None and path.is_relative_to(source.library / "ports") else source.roms
    path = file_under(boundary, path)
    if path.suffix.lower() not in {".cue", ".m3u", ".gdi"}:
        return (path,)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Multidisc descriptor exceeds limit")
    if path.suffix.lower() == ".gdi":
        if len(raw) > 8192 or b"\0" in raw:
            raise ValueError("Invalid GDI descriptor size")
        rows = raw.decode("utf-8").splitlines()
        if not rows or not re.fullmatch(r"[0-9]{1,3}", rows[0].strip()):
            raise ValueError("Invalid GDI track count")
        count = int(rows[0])
        if not 3 <= count <= 99 or len(rows) != count + 1:
            raise ValueError("Incomplete GDI descriptor")
        names = []
        previous = -1
        for index, row in enumerate(rows[1:], 1):
            match = re.fullmatch(r'\s*([0-9]{1,2})\s+([0-9]{1,10})\s+([04])\s+(2048|2352)\s+(?:"([^"\r\n]+)"|(\S+))\s+([0-9]{1,10})\s*', row)
            if not match:
                raise ValueError("Invalid GDI track")
            track, fad, _, sector, quoted, plain, offset = match.groups()
            name = quoted or plain
            ref = Path(name)
            if (int(track) != index or not previous < int(fad) <= 4294967145
                    or int(offset) > 2147483647 or ref.is_absolute()
                    or ".." in ref.parts or any(c in name for c in '\\:"\0')
                    or any(ord(c) < 32 for c in name)):
                raise ValueError("Unsafe GDI track")
            previous = int(fad)
            item = file_under(source.roms, path.parent / ref)
            remaining = item.stat().st_size - int(offset)
            if remaining <= 0 or remaining % int(sector):
                raise ValueError("Invalid GDI track length")
            names.append(name)
    elif path.suffix.lower() == ".cue":
        names = []
        for line in raw.decode("utf-8-sig").splitlines():
            if not re.match(r"^\s*FILE\b", line, re.I):
                continue
            match = re.fullmatch(r'\s*FILE\s+(?:"([^"]+)"|(\S+))\s+[A-Z0-9]+\s*', line, re.I)
            if not match:
                raise ValueError("Invalid CUE track")
            names.append(match.group(1) or match.group(2))
    else:
        names = [row.strip() for row in raw.decode("utf-8-sig").splitlines()
                 if row.strip() and not row.startswith("#")]
    if not names or len(names) > 128:
        raise ValueError("Incomplete multidisc descriptor")
    members = [path]
    for name in names:
        ref = Path(name)
        if ref.is_absolute() or ".." in ref.parts or any(char in name for char in "\\\\:\0"):
            raise ValueError("Unsafe local disc path")
        item = file_under(source.roms, path.parent / ref)
        if path.suffix.lower() == ".m3u":
            if item.suffix.lower() not in {".cue", ".chd", ".pbp"}:
                raise ValueError("Unsupported local disk format")
            members.extend(references(source, item))
        else:
            members.append(item)
    return tuple(dict.fromkeys(members))


def visible_filename(name):
    # EmulationStation receives an opaque marker. Only the displayed name
    # and the persistent identity need to represent the original spelling.
    return bool(name) and not name.startswith(".") and not any(
        ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF or char in "\ufffe\uffff" for char in name)


def gamelist_path(parent, value):
    candidate = Path(value)
    if not value or candidate.is_absolute() or ".." in candidate.parts or any(char in value for char in "\\:\0"):
        raise ValueError("Invalid relative gamelist path")
    return file_under(parent, parent / candidate)


def art_path(parent, value, boundary=None):
    """Allow relative shared artwork only within the admitted USB tree."""
    boundary = parent if boundary is None else boundary
    candidate = Path(value)
    if not value or candidate.is_absolute() or any(ord(c) < 32 or c in "\\:" for c in value):
        raise ValueError("Invalid artwork path")
    # Check each traversed component before accepting a parent step.
    current = parent
    device = boundary.lstat().st_dev
    if not current.is_relative_to(boundary):
        raise ValueError("Artwork base outside USB")
    base = boundary
    for part in parent.relative_to(boundary).parts:
        base /= part
        info = base.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_dev != device:
            raise ValueError("Unsafe artwork base")
    for part in candidate.parts:
        if part == "..":
            if current == boundary:
                raise ValueError("Artwork escaped USB")
            current = current.parent
        else:
            current = current / part
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or info.st_dev != device:
                raise ValueError("Artwork crossed USB boundary")
    return file_under(boundary, current)


def usb_metadata(parent, boundary=None):
    """Read portable ES metadata. The native gamelist remains on its USB."""
    try:
        path = file_under(parent, parent / "gamelist.xml")
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > GAMELIST_LIMIT:
                return {}
            raw = stream.read(GAMELIST_LIMIT + 1)
        if len(raw) > GAMELIST_LIMIT:
            return {}
        document = raw.decode("utf-8-sig")
        if "<!DOCTYPE" in document.upper():
            return {}
        root = XML.fromstring(document)
    except (OSError, ValueError, XML.ParseError):
        return {}
    if root.tag != "gameList":
        return {}
    result = {}
    for row in root.findall("game"):
        try:
            rom = gamelist_path(parent, row.findtext("path", "").strip())
        except (OSError, ValueError):
            continue
        title = row.findtext("name", "").strip()[:256]
        fields = {}
        for field in TEXT_FIELDS:
            value = row.findtext(field, "").strip()
            if value:
                fields[field] = value[:16384 if field == "desc" else 256]
        for field in ART_FIELDS:
            try:
                art = art_path(parent, row.findtext(field, "").strip(), boundary)
            except (OSError, ValueError):
                continue
            if art.suffix.lower() in ART_FORMATS:
                fields[field] = str(art)
        for field in FLAG_FIELDS:
            flag = row.findtext(field, "").strip().lower()
            if flag in {"true", "false"}:
                fields[field] = flag
        for field in COUNT_FIELDS:
            count = row.findtext(field, "").strip()
            if re.fullmatch(r"[0-9]{1,9}", count):
                fields[field] = count
        played = row.findtext("lastplayed", "").strip()
        if ES_DATE.fullmatch(played):
            fields["lastplayed"] = played
        scraped = scrape_date(row)
        if scraped:
            fields["scrap"] = scraped
        result.setdefault(rom, (title, tuple(fields.items())))
    return result


def rom_files(parent, *, recursive):
    """Enumerate ROM directories without following symlinks or crossing devices."""
    if not recursive:
        try:
            yield from sorted(parent.iterdir())
        except OSError:
            return
        return
    device = parent.lstat().st_dev
    for directory, dirs, files in os.walk(parent, followlinks=False):
        base = Path(directory)
        safe = []
        for name in sorted(dirs):
            if not visible_filename(name) or name.lower() in {"images", "media", "videos", "downloaded_images"}:
                continue
            try:
                info = (base / name).lstat()
                if stat.S_ISDIR(info.st_mode) and info.st_dev == device:
                    safe.append(name)
            except OSError:
                continue
        dirs[:] = safe
        yield from (base / name for name in sorted(files))


def combine(sources, cloud=None, *, identity_proofs=None, cloud_available=False):
    """Keep portable USB identities independent, including identical games."""
    proofs = identity_proofs or {}
    result = {}
    for source in sources:  # Kodi settings already supply priority order.
        for system, formats in SUPPORTED.items():
            parent = source.system_directory(system)
            try:
                if not stat.S_ISDIR(parent.lstat().st_mode) or parent.lstat().st_dev != source.roms.lstat().st_dev:
                    continue
                names = rom_files(parent, recursive=source.identity.startswith("usb-") and system != "ports")
            except OSError:
                continue
            usb = source.identity.startswith("usb-")
            metadata = usb_metadata(parent, source.volume or source.library or source.roms) if usb else {}
            entries, dependencies = [], set()
            for item in names:
                if item.suffix.lower() not in formats or not visible_filename(item.stem):
                    continue
                try:
                    members = references(source, item)
                except (OSError, ValueError):
                    continue
                if item.suffix.lower() == ".m3u":
                    dependencies.update(members[1:])
                entries.append(item)
            for item in entries:
                if item in dependencies:
                    continue
                relative = (Path("ports") / item.name).as_posix() if system == "ports" else item.relative_to(source.roms).as_posix()
                proof = proofs.get((source.identity, relative))
                if proof is not None and not IDENTITY.fullmatch(proof):
                    raise ValueError("Untrusted game identity")
                key = f"{system}:{proof}" if proof and not usb else f"{source.identity}:{relative}"
                title, fields = metadata.get(item, ("", ()))
                result.setdefault(key, Entry(key, system, title or item.stem, source.identity, item,
                                            "NATIVE" if system == "ports" else "LOCAL", True, fields,
                                            usb and source.readonly))
    if cloud is not None:
        for system, inventory in cloud.systems.items():
            if not SYSTEM.fullmatch(system):
                raise ValueError("Invalid Cloud system")
            for game_id, game in inventory["games"].items():
                if not IDENTITY.fullmatch(game_id):
                    raise ValueError("Invalid Cloud game identity")
                key = f"{cloud.library}:{system}:{game_id}"
                from native_library import native_cloud_key
                native = native_cloud_key(cloud.library, system, game_id, game)
                if native is not None:
                    key = native
                strategy = game.get("strategy") or "CLOUD_RESOURCE_UNVERIFIED"
                result[key] = Entry(key, system, game["title"], "cloud",
                                    cloud.directory / system / f"{game_id}.cloud",
                                    strategy, (cloud_available if native is None else strategy == "REMOTE_READ"),
                                    tuple(game.get("metadata", {}).items()),
                                    cloud_status=game.get("status", ""))
    return tuple(result.values())
