"""Private persistent ES projection. Cache only presentation, never admission."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from xml.etree import ElementTree as XML

from editorial import durable_replace
from library import SYSTEM, GAMELIST_LIMIT
from profiles import directory

SCHEMA = 1
TOKEN = re.compile(r"[a-f0-9]{64}\.game")


def root_for(home):
    parent = home / ".r32-library"
    parent.mkdir(mode=0o700, exist_ok=True)
    directory(parent, home)
    root = parent / "catalog"
    root.mkdir(mode=0o700, exist_ok=True)
    directory(root, home)
    return root


def baseline_path(runtime, system, catalog_root=None):
    if not SYSTEM.fullmatch(system):
        raise ValueError("Invalid projected system")
    base = runtime if catalog_root is None else catalog_root.parent
    return base / ("catalog-baseline-" + system + ".xml")


def put(path, raw):
    if not path.is_file() or path.is_symlink() or path.read_bytes() != raw:
        durable_replace(path, raw)


def stamp(path, *, folder=False):
    info = path.lstat()
    if not (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode)):
        raise ValueError("Invalid projection cache node")
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def receipt(path):
    try:
        if path.is_symlink() or path.stat().st_size > GAMELIST_LIMIT:
            return {}
        value = json.loads(path.read_bytes())
        return value if isinstance(value, dict) and value.get("schema") == SCHEMA else {}
    except (OSError, ValueError):
        return {}


def same_stamp(path, expected, *, folder=False):
    try:
        return stamp(path, folder=folder) == expected
    except (OSError, ValueError):
        return False


def fingerprint(title, fields):
    return hashlib.sha256(json.dumps([title, list(fields.items())], ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def element(marker, title, fields):
    game = XML.Element("game")
    XML.SubElement(game, "path").text = "./" + marker
    XML.SubElement(game, "name").text = title
    for name, value in fields.items():
        if name == "scrap":
            XML.SubElement(game, "scrap", name="ScreenScraper", date=value)
        else:
            XML.SubElement(game, name).text = value
    return game


def project_system(root, system, records):
    """Reuse unchanged rows and XML; only changed systems are serialized.

    records maps opaque marker to (title, effective metadata). The caller
    always obtains entries through current admission, USB and personal paths.
    """
    if not SYSTEM.fullmatch(system) or not all(TOKEN.fullmatch(k) for k in records):
        raise ValueError("Invalid persistent presentation identity")
    section = root / system
    section.mkdir(mode=0o700, exist_ok=True)
    directory(section, root)
    target = section / "gamelist.xml"
    baseline = baseline_path(root.parent, system, root)
    manifest = root.parent / ("projection-" + system + ".json")
    old = receipt(manifest)
    hashes = {key: fingerprint(*row) for key, row in records.items()}
    keys = list(records)
    baseline_ok = same_stamp(baseline, old.get("baseline"))
    if (baseline_ok and hashes == old.get("rows") and keys == old.get("order")
            and same_stamp(section, old.get("section"), folder=True)
            and same_stamp(target, old.get("target"))):
        return 0, False
    old_nodes = {}
    if baseline_ok:
        try:
            if baseline.stat().st_size <= GAMELIST_LIMIT:
                document = XML.fromstring(baseline.read_bytes())
                if document.tag == "gameList":
                    old_nodes = {row.findtext("path", "").removeprefix("./"): row
                                 for row in document.findall("game")}
        except (OSError, ValueError, XML.ParseError):
            pass
    games = XML.Element("gameList")
    changed = 0
    before = old.get("rows", {})
    if not isinstance(before, dict):
        before = {}
    for marker, (title, fields) in records.items():
        path = section / marker
        if not path.is_file() or path.is_symlink():
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK, 0o600))
        if marker in old_nodes and before.get(marker) == hashes[marker]:
            games.append(old_nodes[marker])
        else:
            games.append(element(marker, title, fields))
            changed += 1
    for stale in section.glob("*.game"):
        if TOKEN.fullmatch(stale.name) and stale.name not in records:
            stale.unlink()
            changed += 1
    raw = XML.tostring(games, encoding="utf-8")
    if len(raw) > GAMELIST_LIMIT:
        raise ValueError("Persistent gamelist too large")
    put(target, raw)
    put(baseline, raw)
    # Commit the receipt last; interruption invalidates the stamps and repairs
    # only derived artifacts on next startup. Personal records remain separate.
    durable_replace(manifest, json.dumps({
        "schema": SCHEMA, "rows": hashes, "order": keys,
        "baseline": stamp(baseline), "target": stamp(target),
        "section": stamp(section, folder=True),
    }, separators=(",", ":")).encode())
    return changed, True

def projection_unchanged(root, system):
    if root is None:
        return False
    old = receipt(root.parent / ("projection-" + system + ".json"))
    return (same_stamp(root / system / "gamelist.xml", old.get("target"))
            and same_stamp(baseline_path(root.parent, system, root), old.get("baseline")))
