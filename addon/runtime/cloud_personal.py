"""Private Cloud metadata overlay. Never publish personal fields to Cloud."""
import json
import os
import re
import stat
from editorial import durable_replace
from profiles import directory, mount_at
from path_trust import descriptor_mount

FIELDS = ("favorite", "playcount", "gametime", "lastplayed")
LIMIT = 16 * 1024 * 1024
TOKEN = re.compile(r"[a-f0-9]{64}")

def valid(field, value):
    if not isinstance(value, str):
        return False
    if field == "favorite":
        return value in ("true", "false")
    if field == "lastplayed":
        return bool(re.fullmatch(r"[0-9]{8}T[0-9]{6}", value))
    return field in ("playcount", "gametime") and bool(re.fullmatch(r"[0-9]{1,9}", value))

def store(home):
    parent = home / "personal"
    parent.mkdir(mode=0o700, exist_ok=True)
    directory(parent, home)
    return parent / "cloud-metadata.json"

def load(home):
    path = store(home)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1
                or descriptor_mount(fd) != mount_at(home)):
            raise ValueError("Unsafe Cloud personal metadata")
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Oversized Cloud personal metadata")
    obj = json.loads(raw)
    if not isinstance(obj, dict) or set(obj) != {"schema", "games"} or obj["schema"] != 1:
        raise ValueError("Invalid Cloud personal metadata")
    rows = obj["games"]
    if not isinstance(rows, dict) or len(rows) > 85000:
        raise ValueError("Invalid Cloud personal games")
    for key, fields in rows.items():
        if not TOKEN.fullmatch(key) or not isinstance(fields, dict) or not all(valid(k,v) for k,v in fields.items()):
            raise ValueError("Invalid Cloud personal entry")
    return rows

def persist(home, entries, runtime, key_for, *, catalog_root=None):
    from usb_gamelist import read_gamelist, projected_marker
    from persistent_library import baseline_path, projection_unchanged
    from native_library import personal_entry
    groups = {}
    for entry in entries:
        if personal_entry(entry):
            groups.setdefault(entry.system, set()).add(key_for(entry))
    if not groups:
        return
    rows = load(home)
    original = json.dumps(rows, sort_keys=True)
    for system, keys in groups.items():
        if projection_unchanged(catalog_root, system):
            continue
        section = (catalog_root or runtime / "catalog") / system
        before, _ = read_gamelist(baseline_path(runtime, system, catalog_root))
        after, _ = read_gamelist(section / "gamelist.xml")
        old = {projected_marker(row, section): row for row in before.findall("game")}
        for row in after.findall("game"):
            marker = projected_marker(row, section)
            if not marker or not marker.endswith(".game") or marker[:-5] not in keys or marker not in old:
                continue
            key = marker[:-5]
            fields = dict(rows.get(key, {}))
            for field in FIELDS:
                value = row.findtext(field, "").strip()
                previous = old[marker].findtext(field, "").strip()
                if value == previous:
                    continue
                if not value:
                    fields.pop(field, None)
                elif valid(field, value):
                    fields[field] = value
            if fields:
                rows[key] = fields
            else:
                rows.pop(key, None)
    if json.dumps(rows, sort_keys=True) != original:
        raw = json.dumps({"schema": 1, "games": rows}, separators=(",", ":")).encode()
        if len(raw) > LIMIT or len(rows) > 85000:
            raise ValueError("Cloud personal metadata limit")
        durable_replace(store(home), raw)


def adopt_verified(home, entries, aliases):
    """Preserve existing USB personal fields under the proved stable marker.

    No legacy data is removed. An existing Cloud record always wins; do
    not guess conflict order from timestamps or rewrite the external disk.
    """
    from live_origin import pair, token
    rows = load(home)
    changed = False
    for remote, local in aliases:
        match = pair(entries, remote, local)
        if not match or remote in rows:
            continue
        _, usb = match
        fields = {k: v for k, v in usb.metadata if k in FIELDS and valid(k, v)}
        if fields:
            rows[token(match[0])] = fields
            changed = True
    if changed:
        raw = json.dumps({"schema": 1, "games": rows}, separators=(",", ":")).encode()
        if len(raw) > LIMIT or len(rows) > 85000:
            raise ValueError("Cloud personal metadata limit")
        durable_replace(store(home), raw)
