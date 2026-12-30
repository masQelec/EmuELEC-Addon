"""Private, stable-key play history for the external KodiELEC game handoff.

ES exits before the real engine starts. The dispatcher records successful
completion, independently of the ephemeral gamelist and writable USB access.
"""
from datetime import datetime
import json
import os
import stat

from cloud_personal import LIMIT, TOKEN, valid
from editorial import durable_replace
from path_trust import descriptor_mount
from profiles import directory, mount_at

FIELDS = ("playcount", "lastplayed")
MAX_GAMES = 85000
MAX_COUNT = 999999999


def store(home):
    parent = home / "personal"
    parent.mkdir(mode=0o700, exist_ok=True)
    directory(parent, home)
    return parent / "play-history.json"


def load(home):
    try:
        fd = os.open(store(home), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1
                or descriptor_mount(fd) != mount_at(home)):
            raise ValueError("Unsafe play history")
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Oversized play history")
    obj = json.loads(raw)
    if (not isinstance(obj, dict) or set(obj) != {"schema", "games"}
            or type(obj["schema"]) is not int or obj["schema"] != 1):
        raise ValueError("Invalid play history")
    rows = obj["games"]
    if not isinstance(rows, dict) or len(rows) > MAX_GAMES:
        raise ValueError("Invalid play history entries")
    for token, fields in rows.items():
        if (not TOKEN.fullmatch(token) or not isinstance(fields, dict)
                or set(fields) != set(FIELDS)
                or not all(valid(k, v) for k, v in fields.items())
                or int(fields["playcount"]) == 0):
            raise ValueError("Invalid play history entry")
    return rows


def merged(metadata, history):
    """Retain the greatest known legacy and private statistics, never sum them."""
    result = dict(metadata)
    if history:
        count = result.get("playcount")
        prior = int(count) if valid("playcount", count) else 0
        result["playcount"] = str(max(prior, int(history["playcount"])))
        date = result.get("lastplayed")
        result["lastplayed"] = max(date if valid("lastplayed", date) else "",
                                   history["lastplayed"])
    return result


def adopt(home, pairs):
    """Copy known legacy history into the stable identity without deleting it.

    Only dispatcher-proven pairs are accepted; never sum potentially identical
    histories. A disconnected source can subsequently display the same record.
    """
    pairs = tuple(pairs)
    if not pairs:
        return
    if not all(TOKEN.fullmatch(target) and TOKEN.fullmatch(old) for target, old in pairs):
        raise ValueError("Invalid history alias")
    rows = load(home)
    changed = False
    for target, old in pairs:
        if old not in rows:
            continue
        result = merged(rows.get(target, {}), rows[old])
        if result != rows.get(target):
            rows[target] = result
            changed = True
    if changed:
        write(home, rows)


def write(home, rows):
    raw = json.dumps({"schema": 1, "games": rows}, separators=(",", ":")).encode()
    if len(raw) > LIMIT or len(rows) > MAX_GAMES:
        raise ValueError("Play history limit")
    durable_replace(store(home), raw)


def record(home, token, metadata, *, now=None):
    """Called exactly once by the serialized dispatcher after a successful exit."""
    if not TOKEN.fullmatch(token):
        raise ValueError("Invalid play history key")
    rows = load(home)
    previous = merged(metadata, rows.get(token))
    count = previous.get("playcount")
    count = int(count) if valid("playcount", count) else 0
    stamp = (datetime.now() if now is None else now).strftime("%Y%m%dT%H%M%S")
    old = previous.get("lastplayed")
    rows[token] = {
        "playcount": str(min(MAX_COUNT, count + 1)),
        "lastplayed": max(stamp, old if valid("lastplayed", old) else ""),
    }
    write(home, rows)
