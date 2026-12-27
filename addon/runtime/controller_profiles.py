"""Read ES hotkey identities without assuming another engine's button numbering.

A shared gameplay button is intentionally not promoted to a single-press
menu action. Engines must explicitly implement a hold or combination for it.
"""
import re
from dataclasses import dataclass
from xml.etree import ElementTree

MAX_CONFIG = 1024 * 1024
GUID = re.compile(r"[0-9a-f]{32}", re.I)
HOTKEY_NAMES = {"hotkey", "hotkeyenable"}


@dataclass(frozen=True)
class Hotkey:
    guid: str
    device_name: str
    button: int
    shared: bool


def parse_hotkeys(raw):
    """Return exact SDL GUID/name identities; omit disabled or ambiguous maps."""
    if len(raw) > MAX_CONFIG or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("Invalid ES input configuration")
    root = ElementTree.fromstring(raw)
    if root.tag != "inputList":
        raise ValueError("Unexpected ES input configuration")
    results = {}
    seen = set()
    for config in root.findall("inputConfig"):
        guid = config.get("deviceGUID", "").lower()
        name = config.get("deviceName", "")
        if config.get("type") != "joystick" or not GUID.fullmatch(guid) or not name:
            continue
        key = (guid, name)
        if key in seen:
            results.pop(key, None)
            continue
        seen.add(key)
        inputs = config.findall("input")
        hotkeys = [item for item in inputs if item.get("name", "").lower() in HOTKEY_NAMES]
        if len(hotkeys) != 1:
            continue
        hotkey = hotkeys[0]
        if hotkey.get("type") != "button" or hotkey.get("value") != "1":
            continue
        raw_button = hotkey.get("id", "")
        if not re.fullmatch(r"[0-9]{1,3}", raw_button) or int(raw_button) > 255:
            continue
        button = int(raw_button)
        shared = any(item is not hotkey and item.get("type") == "button"
                     and re.fullmatch(r"[0-9]{1,3}", item.get("id", ""))
                     and int(item.get("id")) == button for item in inputs)
        results[key] = Hotkey(guid, name, button, shared)
    return results

# SDL's names describe physical positions, not the Nintendo labels used by ES.
_BUTTONS = {"a": "b", "b": "a", "x": "y", "y": "x", "select": "back",
            "start": "start", "leftshoulder": "leftshoulder",
            "rightshoulder": "rightshoulder", "leftthumb": "leftstick",
            "rightthumb": "rightstick", "up": "dpup", "down": "dpdown",
            "left": "dpleft", "right": "dpright",
            "lefttrigger": "lefttrigger", "righttrigger": "righttrigger"}
_AXES = {"leftx": ("leftanalogleft", "leftanalogright"),
         "lefty": ("leftanalogup", "leftanalogdown"),
         "rightx": ("rightanalogleft", "rightanalogright"),
         "righty": ("rightanalogup", "rightanalogdown")}
MAX_MAPPING = 16384


def sdl_mappings(raw):
    """Translate complete, unambiguous ES maps to SDL2 controller identities.

    Never bind a shared gameplay button to GUIDE. Incomplete/ambiguous maps
    retain SDL's normal database rather than guessing gameplay controls.
    """
    hotkeys = parse_hotkeys(raw)
    root = ElementTree.fromstring(raw)
    result = {}
    counts = {}
    for config in root.findall("inputConfig"):
        guid = config.get("deviceGUID", "").lower()
        counts[guid] = counts.get(guid, 0) + 1
        name = config.get("deviceName", "")
        hotkey = hotkeys.get((guid, name))
        if not hotkey or hotkey.shared or not re.fullmatch(r"[ -~]{1,100}", name) or "," in name:
            continue
        items = {}
        duplicate = False
        for item in config.findall("input"):
            key = item.get("name", "").lower()
            if key in items:
                duplicate = True
            items[key] = item
        if duplicate:
            continue
        def value(key):
            item = items.get(key)
            if item is None:
                return None
            raw_id = item.get("id", "")
            if not re.fullmatch(r"[0-9]{1,3}", raw_id) or int(raw_id) > 255:
                return None
            return item.get("type"), int(raw_id), item.get("value")
        mapping = {"guide": f"b{hotkey.button}"}
        for key, logical in _BUTTONS.items():
            entry = value(key)
            if entry is None:
                continue
            kind, index, direction = entry
            if kind == "button" and direction == "1":
                mapping[logical] = f"b{index}"
            elif kind == "hat" and key in {"up", "down", "left", "right"} and direction in {"1", "2", "4", "8"}:
                mapping[logical] = f"h{index}.{direction}"
            elif kind == "axis" and key.endswith("trigger") and direction in {"1", "-1"}:
                mapping[logical] = ("+" if direction == "1" else "-") + f"a{index}"
        for logical, (negative, positive) in _AXES.items():
            a, b = value(negative), value(positive)
            if a and b and a[0] == b[0] == "axis" and a[1] == b[1] and {a[2], b[2]} == {"-1", "1"}:
                mapping[logical] = f"a{a[1]}" + ("~" if a[2] == "1" else "")
        required = {"a", "b", "x", "y", "start", "back", "dpup", "dpdown", "dpleft", "dpright"}
        if not required <= mapping.keys():
            continue
        # Reject ambiguous raw aliases, except triggers can share an axis with opposing directions.
        if len(set(mapping.values())) != len(mapping):
            continue
        # Do not silently drop configured analog/shoulder controls.
        if any(key in items and logical not in mapping for key, logical in _BUTTONS.items()):
            continue
        if any((negative in items or positive in items) and logical not in mapping
               for logical, (negative, positive) in _AXES.items()):
            continue
        result[guid] = ",".join([guid, name] + [f"{k}:{v}" for k, v in sorted(mapping.items())] + ["platform:Linux", ""])
    output = "\n".join(line for guid, line in sorted(result.items()) if counts[guid] == 1)
    if len(output) > MAX_MAPPING:
        raise ValueError("Too many SDL controller mappings")
    return output


def load_sdl_mappings(home):
    """Read only the ES config; never follow user-controlled child links."""
    import os
    import stat
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        folder = os.open(".emulationstation", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
        try:
            config = os.open("es_input.cfg", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=folder)
            with os.fdopen(config, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_CONFIG:
                    raise ValueError("Invalid ES input file")
                return sdl_mappings(stream.read(MAX_CONFIG + 1))
        finally:
            os.close(folder)
    finally:
        os.close(fd)


def optional_mapping(home):
    try:
        return load_sdl_mappings(home)
    except (OSError, ValueError, ElementTree.ParseError):
        return ""

def optional_pause_hotkeys(home):
    """Dedicated, unambiguous ES hotkeys; never change RetroArch SDL mappings.

    Only fully mapped controllers are admitted, and the engine additionally
    checks its own SDL gameplay bindings before using the raw button.
    """
    lines = optional_mapping(home)
    if not lines:
        return ""
    records = []
    for line in lines.splitlines():
        guid, _, rest = line.split(",", 2)
        guide = next((part[7:] for part in rest.split(",") if part.startswith("guide:b")), "")
        if GUID.fullmatch(guid) and re.fullmatch(r"[0-9]{1,3}", guide) and int(guide) <= 255:
            records.append(f"{guid}:{int(guide)};")
    return "".join(records)
