"""Allowlisted device preferences; never accept arbitrary RetroArch directives."""
import json
import math
import os
import stat
from profiles import directory, mount_at

DEFAULTS = {"audio_volume": 0, "video_smooth": False, "video_scale_integer": False}

def normalize(values):
    if not isinstance(values, dict) or values.keys() - DEFAULTS.keys():
        raise ValueError("Unsupported RetroArch preference")
    result = {**DEFAULTS, **values}
    volume = result["audio_volume"]
    if type(volume) not in (int, float) or not -60 <= volume <= 0 or not math.isfinite(volume):
        raise ValueError("Invalid volume")
    for key in ("video_smooth", "video_scale_integer"):
        if type(result[key]) is not bool:
            raise ValueError("Invalid video preference")
    return result

def load(home):
    parent = home / "retroarch"
    try:
        directory(parent, home)
    except FileNotFoundError:
        return {}
    path = parent / "preferences.json"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1
                or mount_at(path) != mount_at(home)):
            raise ValueError("Unsafe RetroArch preferences")
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise ValueError("Oversized RetroArch preferences")
    values = json.loads(raw)
    normalize(values)
    return values

def directives(values):
    normalize(values)
    return "".join(f'{key} = "{str(value).lower()}"\n' for key, value in sorted(values.items()))
