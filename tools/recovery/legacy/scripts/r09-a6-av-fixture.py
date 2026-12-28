"""Generate an original NROM A/V and input test, CC0-1.0, with no external assets."""
from pathlib import Path
import struct
import sys

code = bytearray()
labels = {}
jumps = []


def emit(hex_code):
    code.extend(bytes.fromhex(hex_code))


def label(name):
    labels[name] = len(code)


def branch(opcode, target):
    code.extend((opcode, 0))
    jumps.append((len(code) - 1, target, True))


def jump(target):
    code.extend((0x4C, 0, 0))
    jumps.append((len(code) - 2, target, False))


label("reset")
# SEI, CLD, stack; disable PPU interrupts/rendering and APU frame IRQ.
emit("78 d8 a2 ff 9a e8 8e 00 20 8e 01 20 a9 40 8d 17 40")
for phase in ("first_vblank", "second_vblank"):
    label(phase)
    emit("2c 02 20")
    branch(0x10, phase)
# Enable pulse 1 and set the timer low byte for about 440 Hz NTSC.
emit("a9 01 8d 15 40 a9 fd 8d 02 40 a9 0a 8d 01 20")
label("frame")
emit("2c 02 20")
branch(0x10, "frame")
# Poll all eight buttons; bit 7 is A, bits 3..0 are directions.
emit("a9 01 8d 16 40 a9 00 8d 16 40 85 00 a2 08")
label("read_button")
emit("ad 16 40 4a 26 00 ca")
branch(0xD0, "read_button")
# No press: blue. Directions: distinct palette colour. A: green + pulse.
emit("a5 00 29 0f")
branch(0xF0, "blue")
emit("09 10")
jump("color")
label("blue")
emit("a9 21")
label("color")
emit("85 01 a5 00")
branch(0x10, "silent")
emit("a9 2a 85 01 a9 bf 8d 00 40 a9 08 8d 03 40")
jump("draw")
label("silent")
emit("a9 b0 8d 00 40")
label("draw")
emit("a9 3f 8d 06 20 a9 00 8d 06 20 a5 01 8d 07 20")
emit("a9 00 8d 06 20 8d 06 20 8d 05 20 8d 05 20")
jump("frame")
label("interrupt")
emit("40")

for offset, target, relative in jumps:
    if relative:
        distance = labels[target] - (offset + 1)
        assert -128 <= distance <= 127
        code[offset] = distance & 255
    else:
        struct.pack_into("<H", code, offset, 0x8000 + labels[target])
handler = 0x8000 + labels["interrupt"]
prg = code.ljust(16384 - 6, b"\xea") + struct.pack("<HHH", handler, 0x8000, handler)
header = b"NES\x1a" + bytes((1, 1)) + bytes(10)
Path(sys.argv[1]).write_bytes(header + prg + bytes(8192))
