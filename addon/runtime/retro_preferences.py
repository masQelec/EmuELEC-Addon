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


# SystemConf stores these exact keys in the persistent prototype.conf.  Only
# the selected global/system/game keys are read; nothing is executed or passed
# through verbatim to RetroArch.  Old preferences.json remains authoritative
# for its existing fields unless a user explicitly selects an ES override.
VIDEO_KEYS = {"ratio": {"full", "core", "4/3", "16/9"},
              "integerscale": {"0", "1"}, "smooth": {"0", "1"}, "vsync": {"0", "1"}}
ES_CONFIG_LIMIT = 4 * 1024 * 1024


def native_values(home, system, token):
    import re
    from path_trust import descriptor_mount

    if not isinstance(system, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", system):
        raise ValueError("Invalid system preference key")
    if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token):
        raise ValueError("Invalid game preference key")
    directory(home, home)
    path = home / "prototype.conf"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o022 or info.st_nlink != 1
                or descriptor_mount(stream.fileno()) != mount_at(home)):
            raise ValueError("Unsafe native video preferences")
        raw = stream.read(ES_CONFIG_LIMIT + 1)
    if len(raw) > ES_CONFIG_LIMIT:
        raise ValueError("Oversized native video preferences")
    scopes = ("global", system, f'{system}["{token}.game"]')
    wanted = {f"{scope}.{name}" for scope in scopes for name in VIDEO_KEYS}
    values = {}
    for line in raw.decode("utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key in wanted and value:
            values[key] = value
    result = {}
    for scope in scopes:
        for name, allowed in VIDEO_KEYS.items():
            value = values.get(f"{scope}.{name}")
            if value in allowed:
                result[name] = value
    return result


def launch_directives(legacy, native):
    # The menu's AUTO inherits; default is actual fullscreen, not a 16:9
    # assumption about the display. Integer scale is inherently aspect-safe.
    normalize(legacy)
    if (not isinstance(native, dict) or native.keys() - VIDEO_KEYS.keys()
            or any(not isinstance(value, str) or value not in VIDEO_KEYS[key] for key, value in native.items())):
        raise ValueError("Unsupported native preference")
    ratio = native.get("ratio", "full")
    integer = native.get("integerscale", "1" if legacy.get("video_scale_integer", False) else "0") == "1"
    result = {"video_fullscreen": True, "video_vsync": native.get("vsync", "1") == "1",
              "video_scale_integer": integer, "video_smooth": native.get(
                  "smooth", "1" if legacy.get("video_smooth", False) else "0") == "1",
              "video_force_aspect": ratio != "full" or integer}
    if result["video_force_aspect"]:
        # Libretro aspect-ratio indices follow the existing ES ratio registry:
        # 0 = 4:3, 1 = 16:9, 23 = core provided. Check on physical NG/NE.
        result["aspect_ratio_index"] = {"4/3": 0, "16/9": 1, "core": 23, "full": 23}[ratio]
    if "audio_volume" in legacy:
        result["audio_volume"] = legacy["audio_volume"]
    return "".join(f'{key} = "{str(value).lower()}"\n' for key, value in sorted(result.items()))
