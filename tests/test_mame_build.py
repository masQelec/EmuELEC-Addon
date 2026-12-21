"""Directed host checks of the offline core builder's ELF gate."""
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "build_mame", Path(__file__).resolve().parents[1] / "tools/build-mame.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class ABIGate(unittest.TestCase):
    def check(self, arch, cls, machine, flags=0, kind=3):
        data = bytearray(64)
        data[:7] = b"\x7fELF" + bytes((cls, 1, 1))
        struct.pack_into("<HH", data, 16, kind, machine)
        struct.pack_into("<I", data, 36, flags)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "core.so"
            path.write_bytes(data)
            builder.verify_elf(path, arch)

    def test_ng_hard_float(self):
        self.check("ng", 1, 40, 0x5000400)

    def test_ne_aarch64(self):
        self.check("ne", 2, 183)

    def test_wrong_abi_rejected(self):
        for args in [("ng", 2, 183), ("ne", 1, 40, 0x400), ("ng", 1, 40, 0x200),
                     ("ng", 1, 40, 0x600), ("ne", 2, 62), ("ne", 2, 183, 0, 2)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.check(*args)


if __name__ == "__main__":
    unittest.main()
