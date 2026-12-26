"""Opt-in local Galaxy adapter tests using synthetic assets only."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch, Mock

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon/runtime"))
sys.path.insert(0, str(ROOT / "tools"))

import native_runtime as runtime
import native_runtime_overlay as overlay
import native_session as native

def elf(*headers):
    data = bytearray(64 + 56 * len(headers))
    data[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HH", data, 16, 2, 183)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, len(headers))
    for i, header in enumerate(headers):
        struct.pack_into("<I", data, 64 + i * 56, header)
    return bytes(data)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Overlay(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "lib").mkdir()
        data = elf(1)
        for name in runtime.LIBRARIES:
            (self.root / "lib" / name).write_bytes(data)
        self.manifest = self.root / "SHA256SUMS"
        self.manifest.write_text("".join(f"{sha(data)}  lib/{name}\n" for name in runtime.LIBRARIES))
        self.bin = self.root / "launcher"
        self.bin.write_bytes(data)
        self.addCleanup(patch.stopall)
        patch.object(overlay, "PINNED", {name: sha(data) for name in runtime.PINNED}).start()

    def files(self, arch="ng"):
        return overlay.verified_files(self.root, sha(self.manifest.read_bytes()), self.bin, sha(self.bin.read_bytes()), arch)

    def test_exact_libraries_and_empty_graphics_aliases(self):
        result = self.files()
        self.assertEqual(set(result), set(runtime.PACKAGE_FILES) | {runtime.RECEIPT})
        for alias in runtime.ALIASES:
            self.assertEqual(result[runtime.LIB + alias], b"")
        receipt = json.loads(result[runtime.RECEIPT])
        self.assertEqual(receipt["files"], {p: sha(result[p]) for p in runtime.PACKAGE_FILES})
        self.assertNotIn("galaxy.aarch64", result)

    def test_ne_and_dynamic_launcher_rejected(self):
        with self.assertRaises(ValueError):
            self.files("ne")
        for header in (2, 3):
            self.bin.write_bytes(elf(1, header))
            with self.assertRaises(ValueError):
                self.files()

    def test_library_mutation_and_links_rejected(self):
        target = self.root / "lib/libc.so.6"
        target.write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.files()
        target.unlink()
        target.symlink_to(self.bin)
        with self.assertRaises(ValueError):
            self.files()


class Session(unittest.TestCase):
    def setUp(self):
        self.runtime, self.content = Mock(), Mock()
        self.session = native.NativeSession((self.runtime, "r"), (self.content, "c"), "RMGE01-r0-s1")
        self.platform = Mock()
        self.platform.root = Path("/storage/.kodi/addons/script.emuelec.masqelec")

    def test_selection_credentials_and_variant_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "credential"
            record = {"socket": native.SELECT_PREFIX + "a" * 16, "secret": "b" * 64, "variant": "RMGE01-r0-s1"}
            p.write_text(json.dumps(record))
            a = native.selection(p)
            self.assertEqual(a.source, "native-local")
            self.assertNotEqual(a.key, native.entry("RMGP01-r0-s1").key)
            for change in ({"socket": "/run/other"}, {"variant": "custom"}, {"secret": "bad"}):
                p.write_text(json.dumps(record | change))
                with self.assertRaises(ValueError):
                    native.selection(p)

    def test_game_unit_reuses_existing_security_options(self):
        self.platform.runtime_options.return_value = ["--property=InaccessiblePaths=-/storage/.mnt", "--property=PrivateNetwork=yes"]
        lane = Path("/run/masqelec-native-1234567890abcdef")
        self.session.start_native(self.platform, lane, ["--property=some-bind"])
        args = self.platform.call.call_args.args
        self.assertIn("--unit=" + native.UNIT, args)
        self.assertIn("--property=PrivateNetwork=yes", args)
        self.assertIn("--property=InaccessiblePaths=-/storage/.mnt -/storage/roms", args)
        self.assertIn(f"--property=NoExecPaths={lane}/gamedata {lane}/embedded", args)
        self.assertEqual(args[-2:], (str(self.platform.root / runtime.LAUNCHER), str(lane)))
        self.assertEqual(sum("libMali.so" in a for a in args), 2)

    def test_reject_other_variant_and_cancel_before_unit(self):
        self.assertFalse(self.session.play(self.platform, native.GALAXY_ID, "RMGP01-r0-s1"))
        with patch.object(self.session, "check_preparing"):
            phases = []
            self.assertFalse(self.session.play(self.platform, native.GALAXY_ID, self.session.variant,
                                               report=phases.append, cancelled=lambda: True))
        self.assertEqual(phases, ["VALIDATING", "CANCELLING"])
        self.platform.retire_game_unit.assert_not_called()

    def test_graphics_barrier_and_stop_before_projection_cleanup(self):
        events = []
        @contextmanager
        def projection(*args):
            events.append("project")
            yield Path("/run/test"), []
            args[-1]()
            events.append("unproject")
        self.platform.unit_status.return_value = ("inactive", "0")
        self.platform.property.return_value = "success"
        self.platform.verify_graphics_released.side_effect = lambda: events.append("graphics")
        with patch.object(self.session, "check_preparing"), patch.object(native, "projection", projection), \
             patch.object(native, "stop_game", side_effect=lambda *a: events.append("stop")), \
             patch.object(self.session, "start_native", side_effect=lambda *a: events.append("start")):
            self.assertTrue(self.session.play(self.platform, native.GALAXY_ID, self.session.variant, report=events.append))
        self.assertEqual(events, ["VALIDATING", "project", "LAUNCHING", "graphics", "start",
                                  "stop", "unproject", "graphics", "RESTORING_CATALOG"])


if __name__ == "__main__":
    unittest.main()
