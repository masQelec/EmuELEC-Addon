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
from pause_theme import LABEL_W, LABEL_H, LABELS

MAGIC = b"MQGEOM1\0"
WIDTH, HEIGHT = 640, 360
FRAMES = 5
MAX_RECTS = 4096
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


def geometry(atlas, palette=None, skin=None):
    """Same opaque black and centered white text on every engine.

    Legacy palette/skin arguments are intentionally ignored. Monochrome runs
    avoid the per-pixel themed artwork and keep the GX budget predictable.
    """
    if len(atlas) != LABEL_W * LABEL_H * len(LABELS):
        raise ValueError("Invalid native pause atlas")
    data = bytearray(MAGIC)
    for active, confirming in ((0, False), (1, False), (2, False), (1, True), (2, True)):
        rects = []
        def rect(x, y, w, h, color=(255, 255, 255)):
            rects.append(RECT.pack(x, y, w, h, *color))
        def label(index, cy, selected=False):
            strip = atlas[index*LABEL_W*LABEL_H:(index+1)*LABEL_W*LABEL_H]
            used = [i % LABEL_W for i, v in enumerate(strip) if v >= 128]
            if not used:
                return
            lo, hi = min(used), max(used)+1
            x = (WIDTH-(hi-lo))//2
            y = cy-LABEL_H//2
            for row in range(LABEL_H):
                pixels = strip[row*LABEL_W+lo:row*LABEL_W+hi]
                left = 0
                while left < len(pixels):
                    right = left + 1
                    bright = pixels[left] >= 128
                    while right < len(pixels) and (pixels[right] >= 128) == bright:
                        right += 1
                    if bright:
                        rect(x+left, y+row, right-left, 1)
                    left = right
            if selected:
                for i in range(13):
                    rect(x-18, y+9+i, 2+min(i, 12-i), 1)
        rect(0, 0, WIDTH, HEIGHT, (0, 0, 0))
        if confirming:
            label(5 if active == 1 else 6, 99)
            label(7, 173, True)
            label(8, 219)
        else:
            label(0, 71)
            for i, index in enumerate((1, 5, 6)):
                label(index, 136+i*65, i == active)
        if len(rects) > MAX_RECTS:
            raise ValueError("Native pause geometry exceeds budget")
        data.extend(struct.pack("<I", len(rects)))
        data.extend(b"".join(rects))
    result = bytes(data)
    validate(result)
    return result


def generate(home, root, atlas, language):
    return geometry(atlas.read_bytes())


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
