"""Generate an original NROM test fixture, CC0-1.0, with no external assets."""
from pathlib import Path
import struct
import sys

# 6502 reset routine. Disable IRQ/rendering, wait for PPU vblank, set the
# universal background colour to blue, enable background, and loop.
program = bytearray.fromhex("""
78 d8 a2 ff 9a e8 8e 00 20 8e 01 20
2c 02 20 10 fb
a9 3f 8d 06 20 a9 00 8d 06 20 a9 21 8d 07 20
a9 08 8d 01 20
""")
loop = 0x8000 + len(program)
program += b"\x4c" + struct.pack("<H", loop)
handler = 0x8000 + len(program)
program += b"\x40"  # RTI for NMI and IRQ
prg = program.ljust(16384 - 6, b"\xea") + struct.pack("<HHH", handler, 0x8000, handler)
header = b"NES\x1a" + bytes((1, 1)) + bytes(10)
Path(sys.argv[1]).write_bytes(header + prg + bytes(8192))
