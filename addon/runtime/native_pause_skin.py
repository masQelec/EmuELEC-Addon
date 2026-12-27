"""Bounded, launch-scoped geometry shared by package-owned native ports.

No paths, text, executable bytes or commands are interpreted by the renderer.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
import struct
import tempfile

from path_trust import descriptor_mount
from pause_theme import (FALLBACK, LABEL_W, LABEL_H, LABELS, PANEL_W, PANEL_H,
                         ICON_SIZE, SKIN_MAGIC, SKIN_BYTES, rgb, selected_theme,
                         skin_bytes, themed_atlas)

MAGIC = b"MQGEOM1\0"
WIDTH, HEIGHT = 640, 360
FRAMES = 5
MAX_RECTS = 10000
RECT = struct.Struct("<HHHHBBB")
LIMIT = len(MAGIC) + FRAMES * (4 + MAX_RECTS * RECT.size)
NAME = "pause-native.bin"
RUNTIME = Path("/run/masqelec-retro-runtime")


def key(secret):
    if not isinstance(secret, str) or not re.fullmatch(r"[a-f0-9]{64}", secret):
        raise ValueError("Invalid native pause session")
    return ".native-pause-" + secret


def validate(data):
    if len(data) > LIMIT or not data.startswith(MAGIC):
        raise ValueError("Invalid native pause geometry")
    offset = len(MAGIC)
    for _ in range(FRAMES):
        if offset + 4 > len(data):
            raise ValueError("Truncated native pause geometry")
        count, = struct.unpack_from("<I", data, offset)
        offset += 4
        end = offset + count * RECT.size
        if not 0 < count <= MAX_RECTS or end > len(data):
            raise ValueError("Invalid native pause rectangle count")
        for x, y, w, h, *_ in RECT.iter_unpack(data[offset:end]):
            if not w or not h or x + w > WIDTH or y + h > HEIGHT:
                raise ValueError("Native pause rectangle outside canvas")
        offset = end
    if offset != len(data):
        raise ValueError("Trailing native pause geometry")


def blend(bg, fg, alpha):
    return tuple((b * (255-alpha) + f * alpha)//255 for b, f in zip(bg, fg))


def geometry(atlas, palette=FALLBACK, skin=None):
    if len(atlas) != LABEL_W * LABEL_H * len(LABELS):
        raise ValueError("Invalid native pause atlas")
    if skin is not None and (len(skin) != SKIN_BYTES or not skin.startswith(SKIN_MAGIC)):
        raise ValueError("Invalid native pause skin")
    panel, focus, normal, selected, title = map(rgb, (palette.panel, palette.focus,
                                                     palette.text, palette.selected, palette.title))
    start = len(SKIN_MAGIC) + 1
    data = bytearray(MAGIC)
    for active, confirming in ((0, False), (1, False), (2, False), (1, True), (2, True)):
        rects = []
        def rect(x, y, w, h, color):
            rects.append(RECT.pack(x, y, w, h, *color))
        def runs(x, y, pixels, step, height):
            left = 0
            while left < len(pixels):
                right = left + 1
                while right < len(pixels) and pixels[right] == pixels[left]:
                    right += 1
                if pixels[left] is not None:
                    rect(x + left*step, y, (right-left)*step, height, pixels[left])
                left = right
        def label(index, cy, bg, fg, x=170):
            strip = atlas[index*LABEL_W*LABEL_H:(index+1)*LABEL_W*LABEL_H]
            used = [i % LABEL_W for i, v in enumerate(strip) if v >= 32]
            if not used:
                return
            lo, hi = min(used), max(used)+1
            x += (LABEL_W-(hi-lo))//2
            for row in range(LABEL_H):
                pixels = []
                for a in strip[row*LABEL_W+lo:row*LABEL_W+hi]:
                    a = min(255, ((a+42)//85)*85)
                    pixels.append(blend(bg, fg, a) if a else None)
                runs(x, cy - LABEL_H//2 + row, pixels, 1, 1)
        def icon(index, x, y, bg):
            if skin is None:
                return
            off = start + PANEL_W*PANEL_H*4 + index*ICON_SIZE**2*4
            for row in range(ICON_SIZE):
                pixels = []
                for col in range(ICON_SIZE):
                    p = off + (row*ICON_SIZE+col)*4
                    r, g, b, a = skin[p:p+4]
                    pixels.append(blend(bg, (r,g,b), a) if a else None)
                runs(x, y+row, pixels, 1, 1)
        rect(0, 0, WIDTH, HEIGHT, panel)
        if skin is not None and skin[len(SKIN_MAGIC)] == 1:
            # Decimate artwork only. Keep the localized font at native atlas resolution.
            for row in range(60):
                pixels = []
                for col in range(80):
                    p = start + ((row*PANEL_H//60)*PANEL_W + col*PANEL_W//80)*4
                    pixels.append(tuple(skin[p:p+3]))
                runs(80, 30+row*5, pixels, 6, 5)
        rect(126, 48, 388, 46, panel)
        label((5 if active == 1 else 6) if confirming else 0, 71, panel, title)
        if confirming:
            rect(126, 123, 388, 50, focus)
            label(7, 148, focus, selected)
            icon(7, 142, 136, focus)
            rect(126, 190, 388, 50, panel)
            label(8, 215, panel, normal)
            icon(8, 142, 203, panel)
        else:
            for i, index in enumerate((1, 5, 6)):
                y = 110 + i*65
                bg, fg = (focus, selected) if i == active else (panel, normal)
                rect(126, y, 388, 52, bg)
                label(index, y+26, bg, fg)
                icon(index, 142, y+14, bg)
        if len(rects) > MAX_RECTS:
            # Hostile/dense font or artwork cannot exceed the GX vertex count.
            if skin is not None:
                return geometry(atlas, palette)
            raise ValueError("Native pause geometry exceeds budget")
        data.extend(struct.pack("<I", len(rects)))
        data.extend(b"".join(rects))
    result = bytes(data)
    validate(result)
    return result


def generate(home, root, atlas, language):
    original = atlas.read_bytes()
    theme = selected_theme(home, root)
    if theme is None:
        return geometry(original)
    try:
        glyphs = themed_atlas(theme, original, language, root / "resources/locale")
    except (ImportError, OSError, ValueError, AttributeError, TypeError):
        glyphs = original
    try:
        skin = skin_bytes(theme)
    except (ImportError, OSError, ValueError, SyntaxError, RuntimeError, AttributeError, TypeError):
        skin = None
    try:
        return geometry(glyphs, theme.palette, skin)
    except ValueError:
        return geometry(original, theme.palette)


@contextmanager
def publish(runtime, secret, data):
    validate(data)
    target = runtime / key(secret)
    with tempfile.NamedTemporaryFile(dir=runtime, prefix=".native-pause-", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.replace(temporary, target)
            yield
        finally:
            temporary.unlink(missing_ok=True)
            target.unlink(missing_ok=True)


def stage(runtime, secret, lane, identity):
    """Privileged consumer: no symlinks, no cross-mount reads, bounded data."""
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
    parent = os.open(runtime, flags | os.O_DIRECTORY)
    try:
        info = os.fstat(parent)
        if (info.st_uid, info.st_gid) != identity or info.st_mode & 0o077:
            raise PermissionError("Unsafe native pause directory")
        fd = os.open(key(secret), flags | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or (info.st_uid, info.st_gid) != identity or info.st_mode & 0o077
                    or info.st_size > LIMIT or descriptor_mount(fd) != descriptor_mount(parent)):
                raise PermissionError("Unsafe native pause file")
            data = stream.read(LIMIT+1)
        validate(data)
    finally:
        os.close(parent)
    target = lane / NAME
    with target.open("xb") as file:
        file.write(data)
    target.chmod(0o444)
