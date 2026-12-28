"""Put the EmuELEC background on the released Amlogic framebuffer once."""

import ctypes
import fcntl
import os
from pathlib import Path
import stat
import zlib
from array import array

FB_DEVICE = Path("/dev/fb0")
GET_VARIABLE = 0x4600
GET_FIXED = 0x4602
UNBLANK = 0x4611
ART_SIZES = ((1280, 720), (1920, 1080))
BGRA = [16, 8, 0, 8, 8, 0, 0, 8, 0, 24, 8, 0]


class Fixed(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_char * 16),
        ("smem_start", ctypes.c_ulong),
        ("smem_len", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("type_aux", ctypes.c_uint32),
        ("visual", ctypes.c_uint32),
        ("xpanstep", ctypes.c_uint16),
        ("ypanstep", ctypes.c_uint16),
        ("ywrapstep", ctypes.c_uint16),
        ("line_length", ctypes.c_uint32),
        ("mmio_start", ctypes.c_ulong),
        ("mmio_len", ctypes.c_uint32),
        ("accel", ctypes.c_uint32),
        ("capabilities", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16 * 2),
    ]


def viewport(variable, fixed):
    width, height, virtual_width, virtual_height, x, y, bpp, grayscale = variable[:8]
    if ((width, height) not in ART_SIZES or bpp != 32 or grayscale or list(variable[8:20]) != BGRA
            or fixed.type != 0 or fixed.visual != 2 or x + width > virtual_width
            or y + height > virtual_height or (x + width) * 4 > fixed.line_length):
        return None
    offset = y * fixed.line_length + x * 4
    if offset + (height - 1) * fixed.line_length + width * 4 > fixed.smem_len:
        return None
    return width, height, offset, fixed.line_length



def framebuffer_targets(variable, fixed, layout):
    """Populate only the visible page, or both exact Amlogic OSD pages.

    Called only after the previous renderer released its devices. Never pan,
    change modes, or extrapolate additional pages from video memory size.
    """
    width, height, offset, stride = layout
    offsets = (offset,)
    if (list(variable[:4]) == [width, height, width, height * 2]
            and variable[4] == 0 and variable[5] in (0, height)
            and stride * height * 2 <= fixed.smem_len):
        offsets = (0, stride * height)
    for page in offsets:
        yield width, height, page, stride

def write_frame(fd, image, layout):
    width, height, offset, stride = layout
    row_size = width * 4
    data = memoryview(image)
    if len(data) != row_size * height:
        raise ValueError("Tamaño del fondo de transición inválido")
    elif row_size == stride:
        if os.pwrite(fd, data, offset) != len(data):
            raise OSError("Transferencia incompleta del fondo de EmuELEC")
    else:
        for index in range(height):
            row = data[index * row_size:(index + 1) * row_size]
            if os.pwrite(fd, row, offset + index * stride) != row_size:
                raise OSError("Transferencia incompleta del fondo de EmuELEC")


def read_compressed(path, expected):
    """Bound both encoded input and decoded output; no writable cache."""
    with path.open("rb") as stream:
        raw = stream.read(expected + 65537)
    if len(raw) > expected + 65536:
        raise ValueError("Oversized compressed transition")
    decoder = zlib.decompressobj()
    try:
        data = decoder.decompress(raw, expected + 1)
    except zlib.error as error:
        raise ValueError("Invalid compressed transition") from error
    if len(data) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("Invalid compressed transition size")
    return data


def read_localized(asset, expected, language):
    from native_i18n import asset_language
    locale = asset_language(language)
    if locale == "es":
        with asset.open("rb") as stream:
            return stream.read(expected + 1)
    return read_compressed(asset.parent / "locale" / locale / (asset.name + ".z"), expected)


def splash_strip(height):
    # The message is centered at 80% of the viewport, above the bottom edge.
    return height * 7 // 10, height // 5


def splash_image(assets, prefix, width, height, language):
    if prefix == "startup":
        with (assets / f"startup-{width}x{height}.bgra").open("rb") as source:
            return source.read(width * height * 4 + 1)
    if language is not None:
        from native_i18n import asset_language
        locale = asset_language(language)
        if locale == "es":
            with (assets / f"{prefix}-{width}x{height}.bgra").open("rb") as source:
                return source.read(width * height * 4 + 1)
    with (assets / f"background-{width}x{height}.bgra").open("rb") as source:
        image = source.read(width * height * 4 + 1)
    if len(image) != width * height * 4:
        raise ValueError("Invalid transition background")
    if language is None:
        return image
    top, rows = splash_strip(height)
    strip = read_compressed(assets / "locale" / locale / f"{prefix}-{width}x{height}.bgra.z",
                            width * rows * 4)
    start = top * width * 4
    return image[:start] + strip + image[start + len(strip):]


def show(assets, *, returning=False, language="es_ES"):
    fd = os.open(FB_DEVICE, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISCHR(info.st_mode) or (os.major(info.st_rdev), os.minor(info.st_rdev)) != (29, 0):
            return False
        variable = array("I", [0] * 40)
        fcntl.ioctl(fd, GET_VARIABLE, variable)
        raw = bytearray(ctypes.sizeof(Fixed))
        fcntl.ioctl(fd, GET_FIXED, raw)
        fixed = Fixed.from_buffer(raw)
        if fixed.id != b"OSD FB":
            return False
        layout = viewport(variable, fixed)
        if layout is None:
            return False
        width, height, _, _ = layout
        prefix = "return" if returning else "startup"
        image = splash_image(assets, prefix, width, height, language)
        targets = tuple(framebuffer_targets(variable, fixed, layout))
        for target in targets:
            write_frame(fd, image, target)
        # Amlogic can leave this plane disabled after the previous renderer.
        # Unblank the populated OSD plane without changing the HDMI mode.
        fcntl.ioctl(fd, UNBLANK, 0)
        print(f"R26 VISUAL FB_{prefix.upper()} viewport={width}x{height} pages={len(targets)}", flush=True)
        return True
    finally:
        os.close(fd)
