"""Directed Beetle PCE Fast and signed ROMset checks (not physical emulation)."""
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "addon/runtime")]
import pce_overlay
from direct_content import engine
from engines import (GATED, SYSTEM_ENGINES, SYSTEM_FORMATS,
                     REMOTE_SINGLE_FORMATS, OPTIONAL_SYSTEMS, installed_entries)
from storage import USB_ALIASES


class PCEFast(unittest.TestCase):
    def test_explicit_cpu_and_compilers(self):
        tools = {name: "/sdk/bin/target-" + name for name in
                 ("gcc", "g++", "ar", "ranlib", "nm")}
        for arch in ("ng", "ne"):
            with self.subTest(arch=arch):
                args = pce_overlay.builder.build_command(
                    arch, tools, Path("/sdk/sysroot"), 4)
                self.assertIn("platform=unix", args)
                self.assertIn("HAVE_CDROM=0", args)
                self.assertIn("CACHE_CD=0", args)
                self.assertIn("CC=/sdk/bin/target-gcc --sysroot=/sdk/sysroot", args)
                self.assertEqual("-mfloat-abi=hard" in args[1], arch == "ng")
                self.assertEqual("-mno-outline-atomics" in args[1], arch == "ne")

    def test_signed_core_is_not_replaced(self):
        self.assertEqual(GATED["pcengine"], "mednafen-pce-fast")
        self.assertEqual(SYSTEM_FORMATS["pcengine"], {".pce"})
        self.assertEqual(REMOTE_SINGLE_FORMATS["pcengine"], {"pce"})
        self.assertEqual(OPTIONAL_SYSTEMS["pcengine"],
                         "cores/mednafen_pce_fast_libretro.so")
        self.assertEqual(SYSTEM_ENGINES["mame"], ("mame2003-plus", "fbneo", "mame2010"))
        self.assertEqual(SYSTEM_ENGINES["neogeo"], ("fbneo", "mame2010"))
        self.assertIn("pce", USB_ALIASES["pcengine"])
        self.assertEqual(engine("pcengine", "pce", "mednafen-pce-fast", content_set=True),
                         "mednafen-pce-fast")
        self.assertIsNone(engine("pcengine", "pce", None, content_set=True))
        self.assertIsNone(engine("pcengine", "zip", "mednafen-pce-fast", content_set=True))

    def test_optional_core_gates_only_local_sources(self):
        local = SimpleNamespace(system="pcengine", source="usb-test")
        cloud = SimpleNamespace(system="pcengine", source="cloud")
        self.assertEqual(installed_entries((local, cloud), {}), (cloud,))
        self.assertEqual(installed_entries(
            (local, cloud), {"cores/mednafen_pce_fast_libretro.so": "pinned"}),
            (local, cloud))

    def test_pce_overlay_rejects_tampering(self):
        for arch, cls, machine, flags in (("ng", 1, 40, 0x400), ("ne", 2, 183, 0)):
            with self.subTest(arch=arch), tempfile.TemporaryDirectory() as work:
                source = Path(work) / arch / "mednafen-pce-fast" / "artifact"
                source.mkdir(parents=True)
                binary = bytearray(64)
                binary[:7] = b"\x7fELF" + bytes((cls, 1, 1))
                struct.pack_into("<HH", binary, 16, 3, machine)
                struct.pack_into("<I", binary, 36, flags)
                notice = b"synthetic fixture"
                digest = hashlib.sha256(binary).hexdigest()
                blob = hashlib.sha1(f"blob {len(notice)}\0".encode() + notice).hexdigest()
                (source / "mednafen_pce_fast_libretro.so").write_bytes(binary)
                (source / "COPYING").write_bytes(notice)
                (source / "core-build.json").write_text(json.dumps({
                    "arch": arch, "core": "mednafen-pce-fast",
                    "source": pce_overlay.builder.REPOSITORY,
                    "revision": pce_overlay.builder.REVISION,
                    "sha256": digest, "bytes": len(binary),
                    "license_sha256": hashlib.sha256(notice).hexdigest(),
                    "license_git_blob": blob, "needed": ["libc.so.6"]}))
                with patch.object(pce_overlay.builder, "LICENSE_BLOB", blob):
                    result = pce_overlay.verified_files(Path(work), arch)
                    self.assertIn("cores/mednafen_pce_fast_libretro.so", result)
                    (source / "mednafen_pce_fast_libretro.so").write_bytes(b"tamper")
                    with self.assertRaises(ValueError):
                        pce_overlay.verified_files(Path(work), arch)


if __name__ == "__main__":
    unittest.main()
