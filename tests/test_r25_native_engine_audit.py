"""Test the package-side audit against synthetic readelf reports."""
import unittest
from unittest.mock import patch

from native_runtime import ENGINE, LIB, LIBRARIES
from native_engine_audit import audit, version_tables
from test_native_local import elf


class NativeEngineAudit(unittest.TestCase):
    def setUp(self):
        self.files = {LIB + name: elf(1, 3) for name in LIBRARIES}
        engine = bytearray(elf(1, 3))
        engine[16:18] = b"\x03\x00"
        self.files[ENGINE] = bytes(engine) + b"pause-native.bin\0"
        self.dynamic = {"engine": "\n".join(
            f" (NEEDED) Shared library: [{name}]" for name in
            ("libMali.so", "libSDL2-2.0.so.0", "libc.so.6"))}
        self.versions = {
            "engine": "Version needs section '.gnu.version_r':\n File: libc.so.6 Cnt: 1\n Name: GLIBC_2.38",
            "libc.so.6": "Version definition section '.gnu.version_d':\n Name: GLIBC_2.38",
        }
        self.abi = "4.9.0"

    def report(self, path, option):
        if option == "-l":
            return "[Requesting program interpreter: /lib/ld-linux-aarch64.so.1]"
        if option == "-n":
            return "OS: Linux, ABI: " + self.abi
        if option == "-d":
            return self.dynamic.get(path.name, "")
        if option == "-V":
            return self.versions.get(path.name, "")
        raise AssertionError(option)

    def test_valid_closure(self):
        with patch("native_engine_audit.report", side_effect=self.report):
            self.assertEqual(audit(self.files), 5)

    def test_reject_absolute_and_newer_kernel(self):
        with patch("native_engine_audit.report", side_effect=self.report):
            self.dynamic["engine"] += "\n (NEEDED) Shared library: [/home/build/libMali.so]"
            with self.assertRaisesRegex(ValueError, "unknown native dependency"):
                audit(self.files)
            self.dynamic["engine"] = self.dynamic["engine"].split("\n")[:-1]
            self.dynamic["engine"] = "\n".join(self.dynamic["engine"])
            self.abi = "5.4.0"
            with self.assertRaisesRegex(ValueError, "kernel ABI"):
                audit(self.files)

    def test_reject_rpath_and_version_mismatch(self):
        with patch("native_engine_audit.report", side_effect=self.report):
            self.dynamic["libMali.so"] = "(RUNPATH) [$ORIGIN]"
            with self.assertRaisesRegex(ValueError, "search path"):
                audit(self.files)
            self.dynamic.pop("libMali.so")
            self.versions["libc.so.6"] = "Version definition section:\n Name: GLIBC_2.35"
            with self.assertRaisesRegex(ValueError, "missing GLIBC_2.38"):
                audit(self.files)

    def test_reject_old_adapter(self):
        self.files[ENGINE] = elf(1, 3)
        with self.assertRaisesRegex(ValueError, "pause adapter"):
            audit(self.files)

    def test_versions_grouped_by_provider(self):
        defs, needs = version_tables(
            "Version definition section:\n Name: X\nVersion needs section:\n"
            " File: liba.so Cnt: 2\n Name: A\n Name: B\n File: libb.so Cnt: 1\n Name: C")
        self.assertEqual(defs, {"X"})
        self.assertEqual(needs, {"liba.so": {"A", "B"}, "libb.so": {"C"}})
