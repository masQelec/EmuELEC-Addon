"""Directed receipt, catalog and admission checks (not target execution)."""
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
from platform_overlay import builder, verified_files
from engines import GATED, PLATFORM_SYSTEMS, REMOTE_SINGLE_FORMATS, installed_entries
from dispatcher import catalog_entries
from storage import Source


class PlatformOverlay(unittest.TestCase):
    def test_exact_binaries_and_licenses(self):
        for arch, cls, machine, flags in (("ng", 1, 40, 0x400), ("ne", 2, 183, 0)):
            with self.subTest(arch=arch), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                pins = {}
                for core, (repo, rev, archive, license_name, binary, _) in builder.CORES.items():
                    data = bytearray(64)
                    data[:7] = b"\x7fELF" + bytes((cls, 1, 1))
                    struct.pack_into("<HH", data, 16, 3, machine)
                    struct.pack_into("<I", data, 36, flags)
                    notice = b"fixture notice"
                    digest = hashlib.sha256(data).hexdigest()
                    blob = hashlib.sha1(f"blob {len(notice)}\0".encode() + notice).hexdigest()
                    deps = {"libc.so.6"}
                    pins[(arch, core)] = (digest, blob, deps)
                    folder = root / arch / core / "artifact"
                    folder.mkdir(parents=True)
                    (folder / binary).write_bytes(data)
                    (folder / license_name).write_bytes(notice)
                    (folder / "core-build.json").write_text(json.dumps({
                        "arch": arch, "core": core, "source": repo, "revision": rev,
                        "archive_sha256": archive, "sha256": digest, "bytes": len(data),
                        "needed": sorted(deps), "license_sha256": hashlib.sha256(notice).hexdigest()}))
                with patch.dict(builder.REUSE_PINS, pins):
                    files = verified_files(root, arch)
                    self.assertEqual(len(files), 9)
                    self.assertEqual({name for name in files if name.startswith("cores/")},
                                     set(PLATFORM_SYSTEMS.values()))
                    self.assertTrue(json.loads(files["licenses/picodrive/source.json"])["noncommercial"])
                    (root / arch / "melonds/artifact/LICENSE").write_bytes(b"tampered")
                    with self.assertRaises(ValueError):
                        verified_files(root, arch)

    def test_catalog_has_only_installed_engines_and_expected_formats(self):
        with tempfile.TemporaryDirectory() as work:
            roms = Path(work)
            for folder, titles in {"32x": ("game.32x", "disc.cue"),
                                   "nintendods": ("game.nds", "game.dsi"),
                                   "nintendo64": ("game.z64", "game.v64", "game.n64", "game.ndd")}.items():
                (roms / folder).mkdir()
                for title in titles:
                    (roms / folder / title).touch()
            source = Source("usb-a", roms, True)
            self.assertEqual(catalog_entries((source,), {}, engine_records={}), ())
            records = {name: "pinned" for name in PLATFORM_SYSTEMS.values()}
            entries = catalog_entries((source,), {}, engine_records=records)
            self.assertEqual({entry.system for entry in entries}, set(PLATFORM_SYSTEMS))
            self.assertEqual(len(entries), 5)
            self.assertEqual(GATED["sega32x"], "picodrive")
            self.assertEqual(GATED["nds"], "melonds")
            self.assertEqual(GATED["n64"], "mupen64plus-next")

    def test_cloud_visibility_does_not_authorize_execution(self):
        for system in PLATFORM_SYSTEMS:
            entry = SimpleNamespace(system=system, source="cloud")
            self.assertEqual(installed_entries((entry,), {}), (entry,))
            self.assertNotIn(system, REMOTE_SINGLE_FORMATS)


if __name__ == "__main__":
    unittest.main()
