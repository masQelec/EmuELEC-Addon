"""Bounded ES menu palette for addon-owned renderers. No theme code or images."""
from contextlib import ExitStack
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
from xml.etree import ElementTree as XML

from path_trust import descriptor_mount
from profiles import state_path, state_directory
from presentation import read_optional

MAX_XML = 256 * 1024
MAX_FILES = 32
MAX_DEPTH = 12
THEME_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,95}")
COLOR = re.compile(r"[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?")
ENV = "MASQELEC_PAUSE_PALETTE"
# Only explicit ES menu elements; system/gamelist backgrounds are not menus.
SUBSETS = {"colorset": "ThemeColorSet", "iconset": "ThemeIconSet",
           "menu": "ThemeMenu", "systemview": "ThemeSystemView",
           "gamelistview": "ThemeGamelistView", "region": "ThemeRegion",
           "fontsize": "ThemeFontSize", "aspectratio": "ThemeAspectRatio"}


@dataclass(frozen=True)
class Palette:
    panel: int
    focus: int
    text: int
    selected: int
    title: int

    def encode(self):
        return "".join(f"{color:06x}" for color in
                       (self.panel, self.focus, self.text, self.selected, self.title))


FALLBACK = Palette(0x172332, 0x245e83, 0xffffff, 0xffffff, 0xffffff)


def rgb(value):
    return tuple((value >> shift) & 255 for shift in (16, 8, 0))


def luminance(value):
    channels = [v / 255 for v in rgb(value)]
    linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
    return sum(a * b for a, b in zip(linear, (.2126, .7152, .0722)))


def contrast(a, b):
    a, b = sorted((luminance(a), luminance(b)))
    return (b + .05) / (a + .05)


def readable(text, bg):
    return text if contrast(text, bg) >= 4.5 else max((0, 0xffffff), key=lambda c: contrast(c, bg))


def color(value):
    value = (value or "").strip()
    if not COLOR.fullmatch(value):
        return None
    # ES uses RRGGBBAA; translucent colors cannot be faithfully represented
    # over an unknown background image. Keep the opaque fallback for them.
    if len(value) == 8 and value[6:].lower() != "ff":
        return None
    return int(value[:6], 16)


def checked_xml(raw):
    if len(raw) > MAX_XML:
        raise ValueError("Unsafe theme XML")
    decoded = raw.decode("utf-8-sig")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", decoded, re.I):
        raise ValueError("Unsafe theme XML")
    return XML.fromstring(decoded)


class Reader:
    """Open relative files by descriptor; refuse links, mounts and special nodes."""
    def __init__(self, base, private):
        self.base = base
        self.private = private
        self.count = 0

    def read(self, rel):
        if rel.is_absolute() or not rel.parts or ".." in rel.parts:
            raise ValueError("Theme path escapes root")
        self.count += 1
        if self.count > MAX_FILES:
            raise ValueError("Too many theme includes")
        with ExitStack() as stack:
            flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
            fd = os.open(self.base, flags | os.O_DIRECTORY)
            stack.callback(os.close, fd)
            mount = descriptor_mount(fd)
            owner = os.getuid() if self.private else os.fstat(fd).st_uid
            def check(fd, is_dir):
                info = os.fstat(fd)
                if (descriptor_mount(fd) != mount or info.st_uid != owner
                        or info.st_mode & 0o022 or not
                        (stat.S_ISDIR(info.st_mode) if is_dir else stat.S_ISREG(info.st_mode))
                        or (not is_dir and (info.st_nlink != 1 or info.st_size > MAX_XML))):
                    raise ValueError("Untrusted theme node")
            check(fd, True)
            for i, part in enumerate(rel.parts):
                is_dir = i < len(rel.parts) - 1
                fd = os.open(part, flags | (os.O_DIRECTORY if is_dir else os.O_NONBLOCK), dir_fd=fd)
                stack.callback(os.close, fd)
                check(fd, is_dir)
            with os.fdopen(os.dup(fd), "rb") as stream:
                return checked_xml(stream.read(MAX_XML + 1))


def include_path(current, value):
    if not value or len(value) > 512 or any(c in value for c in ("\\", "$", ":", "\x00")):
        raise ValueError("Unsupported theme include")
    path = current.parent / value
    if Path(value).is_absolute():
        raise ValueError("Absolute theme include")
    parts = []
    for part in path.parts:
        if part == "..":
            if not parts:
                raise ValueError("Theme include escapes root")
            parts.pop()
        else:
            parts.append(part)
    return Path(*parts)


def resolve_menu(reader, settings):
    result = {}
    def visit(path, active):
        if path in active or len(active) >= MAX_DEPTH:
            raise ValueError("Cyclic or deeply nested theme")
        tree = reader.read(path)
        if tree.tag != "theme":
            raise ValueError("Invalid theme root")
        for node in tree:
            if node.tag == "include":
                subset = node.get("subset")
                if subset and (subset not in SUBSETS or not node.get("name")
                               or settings.get(SUBSETS[subset]) != node.get("name")):
                    continue
                visit(include_path(path, (node.text or "").strip()), (*active, path))
            elif node.tag == "view" and "menu" in re.split(r"[,\s]+", node.get("name", "")):
                for element in node:
                    if element.tag not in ("menuBackground", "menuText", "menuTitle"):
                        continue
                    for prop in element:
                        if prop.tag not in ("color", "selectorColor", "selectedColor"):
                            continue
                        value = color(prop.text)
                        if value is not None:
                            result[element.tag, prop.tag] = value
    visit(Path("theme.xml"), ())
    if not result:
        return None
    panel = result.get(("menuBackground", "color"), FALLBACK.panel)
    focus = result.get(("menuText", "selectorColor"), FALLBACK.focus)
    if contrast(panel, focus) < 1.5:
        focus = max((0, 0xffffff), key=lambda c: contrast(c, panel))
    text = readable(result.get(("menuText", "color"), FALLBACK.text), panel)
    selected = readable(result.get(("menuText", "selectedColor"), text), focus)
    title = readable(result.get(("menuTitle", "color"), text), panel)
    return Palette(panel, focus, text, selected, title)


def selected_palette(home, root):
    """Use only the packaged themes root or private ES roots. Fail closed."""
    try:
        home, root = Path(home), Path(root)
        profile = home / ".emulationstation"
        cfg = checked_xml(read_optional(profile / "es_settings.cfg", home))
        if cfg.tag != "config":
            return None
        settings = {n.get("name"): n.get("value") for n in cfg.findall("string")}
        name = settings.get("ThemeSet") or ""
        if not THEME_NAME.fullmatch(name):
            return None
        ini = dict(line.split("=", 1) for line in
                   read_optional(profile / "emulationstation.ini", home).decode().splitlines()
                   if "=" in line and not line.startswith(("#", ";")))
        packaged = root / "bin/themes"
        private = (profile / "themes", home / "themes")
        configured = ini.get("system.themes")
        system = state_path(Path(os.path.abspath(profile / configured)), home) if configured else packaged
        if system not in (packaged, *private):
            return None
        for base in dict.fromkeys((*private, system)):
            candidate = base / name
            if not os.path.lexists(candidate):
                continue
            if candidate.resolve(strict=True) != candidate:
                return None
            if base in private:
                from profiles import directory
                directory(base, home)
                if candidate.is_symlink() or descriptor_root_mount(candidate) != descriptor_root_mount(home):
                    return None
            return resolve_menu(Reader(candidate, base in private), settings)
    except (OSError, ValueError, XML.ParseError, UnicodeError, RecursionError):
        return None
    return None


def descriptor_root_mount(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        return descriptor_mount(fd)
    finally:
        os.close(fd)


def runtime_palette(root):
    try:
        return selected_palette(state_directory(os.environ["MASQELEC_DATA"]), root)
    except (OSError, ValueError, KeyError):
        return None


def bgra(value):
    return bytes((*reversed(rgb(value)), 255))


def tint_panel(image, palette):
    """Map the packaged monochrome text strip onto opaque theme colors."""
    if len(image) % 4:
        raise ValueError("Invalid theme panel")
    output = bytearray(image)
    for channel, (background, foreground) in enumerate(zip(
            reversed(rgb(palette.panel)), reversed(rgb(palette.text)))):
        lut = bytes((background * (255 - a) + foreground * a) // 255 for a in range(256))
        output[channel::4] = image[channel::4].translate(lut)
    return output
