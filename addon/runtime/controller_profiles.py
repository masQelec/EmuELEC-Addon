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
