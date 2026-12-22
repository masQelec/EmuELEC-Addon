"""MAME lab overlay, local platform separation, and digest gate."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "addon/runtime")]
from mame_overlay import BINARIES, SOURCES, verified_files
from engines import GATED, REMOTE_SINGLE_FORMATS, installed_entries
from library import combine
from dispatcher import catalog_entries
from storage import Source


class MameOverlay(unittest.TestCase):
    def test_pinned_artifact_gate(self):
        for arch, cls, machine, flags in (("ng", 1, 40, 0x400), ("ne", 2, 183, 0)):
            with self.subTest(arch=arch), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                pins, sources = {}, {}
                for core, spec in SOURCES.items():
                    repo, revision, archive, license_name, _, deps = spec
                    data = bytearray(64)
                    data[:7] = b"\x7fELF" + bytes((cls, 1, 1))
                    struct.pack_into("<HH", data, 16, 3, machine)
                    struct.pack_into("<I", data, 36, flags)
                    license_data = b"test license"
                    digest = hashlib.sha256(data).hexdigest()
                    pins[core] = digest
                    sources[core] = (repo, revision, archive, license_name,
                                     hashlib.sha1(f"blob {len(license_data)}\0".encode() + license_data).hexdigest(), deps)
                    directory = root / arch / core / "artifact"
                    directory.mkdir(parents=True)
                    (directory / f"{core}_libretro.so").write_bytes(data)
                    (directory / license_name).write_bytes(license_data)
                    (directory / "core-build.json").write_text(json.dumps({
                        "arch": arch, "core": core, "source": repo, "revision": revision,
                        "archive_sha256": archive, "sha256": digest, "bytes": len(data),
                        "needed": sorted(deps), "license_sha256": hashlib.sha256(license_data).hexdigest()}))
                with patch.dict(BINARIES, {arch: pins}), patch.dict(SOURCES, sources):
                    files = verified_files(root, arch)
                    self.assertEqual(len(files), 6)
                    self.assertIn("cores/mame2010_libretro.so", files)
                    path = root / arch / "mame2010/artifact/mame2010_libretro.so"
                    path.write_bytes(b"tampered")
                    with self.assertRaises(ValueError):
                        verified_files(root, arch)

    def test_platforms_are_not_interchangeable(self):
        with tempfile.TemporaryDirectory() as work:
            roms = Path(work)
            for system in ("arcade", "fbneo", "mame", "mame2010"):
                (roms / system).mkdir()
                (roms / system / "example.zip").touch()
            entries = combine((Source("usb-a", roms, True),))
            self.assertEqual({e.system for e in entries}, {"arcade", "fbneo", "mame", "mame2010"})
            self.assertEqual(len({e.key for e in entries}), 4)
            self.assertEqual({e.system for e in installed_entries(entries, {})}, {"arcade", "fbneo"})
            records = {"cores/mame2003_plus_libretro.so": "pinned"}
            self.assertEqual({e.system for e in installed_entries(entries, records)}, {"arcade", "fbneo", "mame"})
            self.assertEqual({e.system for e in catalog_entries((Source("usb-a", roms, True),), {}, engine_records=records)},
                             {"arcade", "fbneo", "mame"})
            self.assertEqual(GATED["mame"], "mame2003-plus")
            self.assertEqual(GATED["mame2010"], "mame2010")
            self.assertEqual(GATED["arcade"], "fbneo")
            self.assertFalse({"arcade", "fbneo", "mame", "mame2010"} & REMOTE_SINGLE_FORMATS.keys())

    def test_remote_entries_still_visible_but_no_remote_admission(self):
        entry = SimpleNamespace(system="mame", source="cloud")
        self.assertEqual(installed_entries((entry,), {}), (entry,))
        self.assertNotIn("mame", REMOTE_SINGLE_FORMATS)


if __name__ == "__main__":
    unittest.main()
