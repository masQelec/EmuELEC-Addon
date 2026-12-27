"""Synthetic producer and projection tests; never use commercial game content."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from contextlib import contextmanager

from test_native_local import elf, sha
import test_native_local
import test_native_usb
import native_runtime as runtime
import native_runtime_overlay as overlay
import native_session as native

class PackagedOverlay(unittest.TestCase):
    def test_explicit_engine_and_digest(self):
        fixture = test_native_local.Overlay()
        fixture.setUp()
        try:
            engine = fixture.root / "engine"
            data = elf(1, 3)
            engine.write_bytes(data)
            args = (fixture.root, sha(fixture.manifest.read_bytes()), fixture.bin,
                    sha(fixture.bin.read_bytes()), "ng")
            files = overlay.verified_files(*args, engine=engine, engine_sha=sha(data))
            self.assertEqual(files[runtime.ENGINE], data)
            self.assertIn(b"emuelec-native-runtime/2", files[runtime.RECEIPT])
            for digest in (None, "0"*64):
                with self.assertRaises(ValueError):
                    overlay.verified_files(*args, engine=engine, engine_sha=digest)
            with self.assertRaises(ValueError):
                overlay.verified_files(*args[:-1], "ne", engine=engine, engine_sha=sha(data))
        finally:
            fixture.doCleanups()

class PackagedUSB(unittest.TestCase):
    def test_content_only_and_legacy_executable_ignored(self):
        fixture = test_native_usb.USBFixture()
        fixture.setUp()
        try:
            binary = fixture.port / "galaxy.aarch64"
            binary.unlink()
            tree, snapshot, variant = native.usb_content(fixture.source, packaged=True)
            self.assertNotIn(binary, snapshot)
            with self.assertRaises(OSError):
                native.usb_content(fixture.source)
            binary.write_bytes(b"not an executable")
            # Recreated fixture must be independent of the developer umask.
            binary.chmod(0o644)
            tree, snapshot, variant = native.usb_content(fixture.source, packaged=True)
            self.assertNotIn(binary, snapshot)
            tree.verify(snapshot)
            with self.assertRaises(ValueError):
                native.usb_content(fixture.source)
            personal = Mock()
            personal.load.side_effect = lambda state, **_: (state / "saves").mkdir(mode=0o700)
            with patch.object(native, "RUN_ROOT", fixture.root), patch.object(native, "ram_lane"), \
                 patch.object(native, "stage_packaged_engine",
                              side_effect=lambda r,s,p: p.write_bytes(b"package")) as stage:
                with native.projection(tree, snapshot, variant, lambda: None,
                                       usb_state=(personal,(os.getuid(),os.getgid())),
                                       packaged_engine=("runtime","snapshot")) as (lane, binds):
                    self.assertEqual((lane / "galaxy.aarch64").read_bytes(), b"package")
                    self.assertEqual(len(binds), 2)
                    stage.assert_called_once()
        finally:
            fixture.doCleanups()

class EngineStage(unittest.TestCase):
    def test_digest_and_snapshot(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            engine = root / runtime.ENGINE
            engine.parent.mkdir(parents=True)
            data = elf(1,3)
            engine.write_bytes(data)
            (root / "SHA256SUMS").write_text(f"{sha(data)}  {runtime.ENGINE}\n")
            info = engine.stat()
            with engine.open("rb") as stream:
                mount = native.descriptor_mount(stream.fileno())
            snapshot = {engine: (type("Mount", (), {"mount_id": mount})(),
                                 info.st_ino, info.st_mode, info.st_uid, info.st_gid,
                                 (info.st_size, info.st_mtime_ns, info.st_ctime_ns))}
            @contextmanager
            def opened():
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    yield fd, snapshot
                finally:
                    os.close(fd)
            tree = Mock()
            tree.root = root
            tree.open.side_effect = opened
            staged = root / "staged"
            native.stage_packaged_engine(tree, snapshot, staged)
            self.assertEqual(staged.read_bytes(), data)
            self.assertEqual(staged.stat().st_mode & 0o777, 0o555)
            (root / "SHA256SUMS").write_text(f"{'0'*64}  {runtime.ENGINE}\n")
            with self.assertRaises(ValueError):
                native.stage_packaged_engine(tree, snapshot, root / "wrong")
            engine.write_bytes(b"modified")
            with self.assertRaises(PermissionError):
                native.stage_packaged_engine(tree, snapshot, root / "mutated")
