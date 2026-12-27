"""Resolve ES menu styling and bounded, non-executable renderer assets."""
from contextlib import ExitStack
from io import BytesIO
import tempfile
from dataclasses import dataclass
import os
import math
from pathlib import Path
import re
import stat
import struct
import zlib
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
SKIN_ENV = "MASQELEC_PAUSE_SKIN"
MAX_RESOURCE = 8 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
PANEL_W, PANEL_H = 416, 316
ICON_SIZE = 24
LABEL_W, LABEL_H = 300, 32
LABELS = ("Pause", "Resume", "Save state slot", "Save state", "Load state",
          "Restart game", "Exit game", "Confirm", "Cancel", "-", *tuple("0123456789"))
SKIN_MAGIC = b"MQSKIN1\0"
SKIN_BYTES = len(SKIN_MAGIC) + 1 + PANEL_W * PANEL_H * 4 + len(LABELS) * ICON_SIZE**2 * 4
# Only explicit semantically matching menu icons; never borrow system logos.
ICON_LABELS = {"iconResume": 1, "iconRestart": 5, "iconQuit": 6, "iconExit": 6,
               "iconSaveState": 3, "iconLoadState": 4, "iconConfirm": 7, "iconCancel": 8}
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

    def read_bytes(self, rel, limit):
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
                        or (not is_dir and (info.st_nlink != 1 or info.st_size > limit))):
                    raise ValueError("Untrusted theme node")
            check(fd, True)
            for i, part in enumerate(rel.parts):
                is_dir = i < len(rel.parts) - 1
                fd = os.open(part, flags | (os.O_DIRECTORY if is_dir else os.O_NONBLOCK), dir_fd=fd)
                stack.callback(os.close, fd)
                check(fd, is_dir)
            with os.fdopen(os.dup(fd), "rb") as stream:
                data = stream.read(limit + 1)
                if len(data) > limit:
                    raise ValueError("Oversized theme resource")
                return data

    def read(self, rel):
        return checked_xml(self.read_bytes(rel, MAX_XML))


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


def resolve_properties(reader, settings):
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
                    if element.tag not in ("menuBackground", "menuText", "menuTitle", "menuIcons"):
                        continue
                    for prop in element:
                        if prop.tag in ("color", "selectorColor", "selectedColor"):
                            value = color(prop.text)
                            if value is not None:
                                result[element.tag, prop.tag] = value
                        elif element.tag in ("menuText", "menuTitle") and prop.tag == "fontSize":
                            try:
                                size = float((prop.text or "").strip())
                                if math.isfinite(size) and 0.01 <= size <= 0.20:
                                    result[element.tag, prop.tag] = size
                            except ValueError:
                                pass
                        elif ((element.tag == "menuBackground" and prop.tag == "path")
                              or (element.tag in ("menuText", "menuTitle") and prop.tag == "fontPath")
                              or (element.tag == "menuIcons" and prop.tag in ICON_LABELS)):
                            # Bad optional assets do not invalidate otherwise usable colors.
                            key = (element.tag, prop.tag)
                            try:
                                result[key] = include_path(path, (prop.text or "").strip())
                            except ValueError:
                                result.pop(key, None)
    visit(Path("theme.xml"), ())
    return result


def palette_from(result):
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


def resolve_menu(reader, settings):
    return palette_from(resolve_properties(reader, settings))


@dataclass(frozen=True)
class Theme:
    palette: Palette
    reader: Reader
    properties: dict


def selected_theme(home, root):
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
            reader = Reader(candidate, base in private)
            props = resolve_properties(reader, settings)
            palette = palette_from(props)
            return Theme(palette, reader, props) if palette else None
    except (OSError, ValueError, XML.ParseError, UnicodeError, RecursionError):
        return None
    return None


def selected_palette(home, root):
    theme = selected_theme(home, root)
    return theme.palette if theme else None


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


def portable_png(raw, size, *, cover):
    """Small standard-library fallback for non-interlaced RGB/RGBA 8-bit PNG."""
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    cursor = 8
    compressed = bytearray()
    width = height = channels = 0
    ended = False
    while cursor + 12 <= len(raw):
        length, kind = struct.unpack_from(">I4s", raw, cursor)
        if length > len(raw) - cursor - 12:
            return None
        data = raw[cursor+8:cursor+8+length]
        if zlib.crc32(kind + data) != struct.unpack_from(">I", raw, cursor+8+length)[0]:
            return None
        if kind == b"IHDR":
            if cursor != 8 or length != 13:
                return None
            width, height, depth, typ, compression, filtering, interlace = struct.unpack(">IIBBBBB", data)
            if (not 0 < width <= 4096 or not 0 < height <= 4096
                    or width*height > 2560*1440 or depth != 8 or typ not in (2, 6)
                    or compression or filtering or interlace):
                return None
            channels = 3 if typ == 2 else 4
        elif kind == b"IDAT":
            if not channels or ended:
                return None
            compressed.extend(data)
        elif kind == b"IEND":
            if length or not channels:
                return None
            ended = True
            cursor += 12
            break
        elif kind in (b"tRNS", b"acTL", b"fcTL", b"fdAT") or not kind[0] & 32:
            # Unsupported transparency/critical chunks are not silently ignored.
            return None
        cursor += length + 12
    if not ended or cursor != len(raw) or not compressed:
        return None
    stride = width*channels
    expected = height*(stride+1)
    decoder = zlib.decompressobj()
    try:
        data = decoder.decompress(compressed, expected+1)
    except zlib.error:
        return None
    if len(data) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        return None
    pixels = bytearray(stride*height)
    previous = bytearray(stride)
    for y in range(height):
        offset = y*(stride+1)
        mode = data[offset]
        row = bytearray(data[offset+1:offset+1+stride])
        if mode not in range(5):
            return None
        if mode:
            for x in range(stride):
                a = row[x-channels] if x >= channels else 0
                b = previous[x]
                c = previous[x-channels] if x >= channels else 0
                if mode == 1:
                    predict = a
                elif mode == 2:
                    predict = b
                elif mode == 3:
                    predict = (a+b)//2
                else:
                    p = a+b-c
                    pa, pb, pc = abs(p-a), abs(p-b), abs(p-c)
                    predict = a if pa <= pb and pa <= pc else b if pb <= pc else c
                row[x] = (row[x]+predict)&255
        pixels[y*stride:(y+1)*stride] = row
        previous = row
    out_w, out_h = size
    scale = max(out_w/width, out_h/height) if cover else min(1, out_w/width, out_h/height)
    scaled_w, scaled_h = max(1, round(width*scale)), max(1, round(height*scale))
    left, top = (out_w-scaled_w)//2, (out_h-scaled_h)//2
    output = bytearray(out_w*out_h*4)
    for y in range(max(0, top), min(out_h, top+scaled_h)):
        sy = min(height-1, (y-top)*height//scaled_h)
        for x in range(max(0, left), min(out_w, left+scaled_w)):
            sx = min(width-1, (x-left)*width//scaled_w)
            src, dst = sy*stride+sx*channels, (y*out_w+x)*4
            output[dst:dst+channels] = pixels[src:src+channels]
            if channels == 3:
                output[dst+3] = 255
    return bytes(output)


def raster(theme, key, size):
    """Decode bounded local raster images, not SVG or external URLs."""
    path = theme.properties.get(key)
    if path is None or path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        return None
    cover = key == ("menuBackground", "path")
    try:
        data = theme.reader.read_bytes(path, MAX_RESOURCE)
    except (OSError, ValueError):
        return None
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return portable_png(data, size, cover=cover) if path.suffix.lower() == ".png" else None
    try:
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
            if (not 0 < image.width <= 4096 or not 0 < image.height <= 4096
                    or image.width * image.height > MAX_PIXELS
                    or getattr(image, "n_frames", 1) != 1):
                return None
            rgba = image.convert("RGBA")
            if cover:
                return ImageOps.fit(rgba, size, method=Image.Resampling.LANCZOS).tobytes()
            rgba.thumbnail(size, Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", size)
            canvas.paste(rgba, ((size[0] - rgba.width)//2, (size[1] - rgba.height)//2))
            return canvas.tobytes()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def font_data(theme, element):
    path = theme.properties.get((element, "fontPath"))
    if path is None or path.suffix.lower() not in (".ttf", ".otf"):
        return None
    try:
        return theme.reader.read_bytes(path, MAX_RESOURCE)
    except (OSError, ValueError):
        return None


def themed_atlas(theme, original, language, locale_dir):
    """Preserve each verified packaged glyph strip if its theme font is unusable."""
    from PIL import Image, ImageDraw, ImageFont
    from native_i18n import asset_language, translator
    if len(original) != LABEL_W * LABEL_H * len(LABELS):
        raise ValueError("Invalid pause atlas")
    normal = font_data(theme, "menuText")
    title = font_data(theme, "menuTitle") or normal
    if not (normal or title):
        return original
    output = bytearray(original)
    translate = translator(asset_language(language), locale_dir)
    for index, key in enumerate(LABELS):
        source = title if index == 0 else normal
        if not source:
            continue
        label = translate(key) if index < 9 else key
        limit = 198 if index == 2 else 16 if index >= 9 else LABEL_W
        try:
            # Font objects are short-lived and loaded from bytes, never theme paths.
            strip = Image.new("L", (LABEL_W, LABEL_H))
            draw = ImageDraw.Draw(strip)
            element = "menuTitle" if index == 0 else "menuText"
            relative = theme.properties.get((element, "fontSize"), 24 / 360)
            target = min(30, max(12, round(relative * 360)))
            for size in range(target, 11, -1):
                font = ImageFont.truetype(BytesIO(source), size)
                box = draw.textbbox((0, 0), label, font=font)
                if box[2]-box[0] <= limit and box[3]-box[1] <= LABEL_H:
                    break
            else:
                continue
            # Detect missing characters via the font's .notdef glyph.
            missing = font.getmask("\U0010ffff")
            if any(not c.isspace() and bytes(font.getmask(c)) == bytes(missing)
                   for c in label):
                continue
            draw.text((-box[0], (LABEL_H-(box[3]-box[1]))//2-box[1]),
                      label, font=font, fill=255)
            if strip.getbbox():
                start = index * LABEL_W * LABEL_H
                output[start:start + LABEL_W * LABEL_H] = strip.tobytes()
        except (OSError, ValueError, UnicodeError):
            continue
    return bytes(output)


def skin_bytes(theme):
    """Fixed-size RGBA payload: background flag, panel, then semantic icons."""
    background = raster(theme, ("menuBackground", "path"), (PANEL_W, PANEL_H))
    color = rgb(theme.palette.panel)
    panel = bytearray(bytes((*color, 255)) * (PANEL_W*PANEL_H))
    if background is not None:
        for i in range(0, len(panel), 4):
            alpha = background[i+3]
            for c in range(3):
                panel[i+c] = (color[c]*(255-alpha) + background[i+c]*alpha)//255
    icons = [bytes(ICON_SIZE**2 * 4) for _ in LABELS]
    found = False
    for name, index in ICON_LABELS.items():
        icon = raster(theme, ("menuIcons", name), (ICON_SIZE, ICON_SIZE))
        if icon is not None and any(icon[3::4]):
            icons[index] = icon
            found = True
    if background is None and not found:
        return None
    result = SKIN_MAGIC + bytes([background is not None]) + panel + b"".join(icons)
    assert len(result) == SKIN_BYTES
    return bytes(result)


def prepare_assets(theme, atlas, language, root, workspace, stack):
    """Stage private launch-scoped files; optional codecs never block gameplay.

    These are data only. The original verified atlas remains the fallback.
    """
    if not any(isinstance(v, Path) for v in theme.properties.values()):
        return {}
    try:
        original = atlas.read_bytes()
        try:
            glyphs = themed_atlas(theme, original, language, root / "resources/locale")
        except (ImportError, OSError, ValueError, AttributeError, TypeError):
            glyphs = original
        skin = skin_bytes(theme)
        result = {}
        for key, data, suffix in (("MASQELEC_PAUSE_ASSET", glyphs if glyphs != original else None, ".mask"),
                                  (SKIN_ENV, skin, ".skin")):
            if data is None:
                continue
            file = stack.enter_context(tempfile.NamedTemporaryFile(dir=workspace, prefix=".pause-", suffix=suffix))
            file.write(data)
            file.flush()
            result[key] = file.name
        return result
    except (ImportError, OSError, ValueError, SyntaxError, RuntimeError, AttributeError, TypeError):
        # Firmware Python may not have Pillow; keep the validated R25-B.1 palette.
        return {}
