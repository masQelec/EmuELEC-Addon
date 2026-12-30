"""Synthetic R22 USB boundaries; physical systemd namespaces tested on MASTER."""
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import native_session as native
from native_registry import GAMES, GALAXY_ID
from path_trust import Mount, descriptor_mount
from storage import Source
from test_native_local import elf, sha
from usb_persistence import create_archive, restore_archive


class USBFixture(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.volume = self.root / "volume"
        self.port = self.volume / "emulators/roms/ports/smg"
        (self.port / "gamedata").mkdir(parents=True)
        (self.port / "embedded").mkdir()
        binary = elf(1)
        (self.port / "galaxy.aarch64").write_bytes(binary)
        (self.port / "gamedata/.prepared").write_text("RMGE01 revision 0, setup 1\n")
        (self.port / "embedded/data").write_bytes(b"fixture")
        for path in (self.port, *self.port.rglob("*")):
            path.chmod(0o755 if path.is_dir() else 0o644)
        fd = os.open(self.volume, os.O_RDONLY | os.O_DIRECTORY)
        try:
            mount, dev = descriptor_mount(fd), os.fstat(fd).st_dev
        finally:
            os.close(fd)
        self.mount = Mount(mount, 2, f"{os.major(dev)}:{os.minor(dev)}", "/",
                           self.volume, "ext4", False, False)
        self.source = Source("usb-FIXTURE", self.port.parent.parent, False,
                             self.port.parent.parent.parent, self.volume, mount)
        self.addCleanup(patch.stopall)
        self.mounts = patch.object(native, "read_mounts", return_value=[self.mount]).start()
        original = GAMES[GALAXY_ID]
        game = replace(original, variants={"aarch64": replace(original.variants["aarch64"], sha256=sha(binary))})
        patch.object(native, "GAMES", {GALAXY_ID: game}).start()
        # Fixture is owned by current developer, device checks remain real.
        def fixture_owner(path, info, mount, *, directory):
            self.assertEqual(info.st_uid, os.getuid())
            if (info.st_mode & 0o022 or not
                    (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
                raise PermissionError("unsafe fixture")
        patch.object(native, "check_node", fixture_owner).start()

    def test_exact_source_and_mutation(self):
        tree, snapshot, variant = native.usb_content(self.source)
        self.assertEqual(variant, "RMGE01-r0-s1")
        self.assertEqual(tree.root, self.port)
        (self.port / "embedded/data").write_bytes(b"modified")
        with self.assertRaises(PermissionError):
            tree.verify(snapshot)

    def test_wrong_mount_readonly_and_nested_rejected(self):
        for mount in (replace(self.mount, fs="fuse.rclone"), replace(self.mount, readonly=True),
                      replace(self.mount, mount_id=self.mount.mount_id + 1)):
            with self.subTest(mount=mount):
                self.mounts.return_value = [mount]
                with self.assertRaises(PermissionError):
                    native.USBTree(self.source)
        self.mounts.return_value = [self.mount, replace(self.mount, mount_id=500, target=self.port / "embedded")]
        with self.assertRaises(PermissionError):
            native.USBTree(self.source)

    def test_links_and_wrong_executable_rejected(self):
        path = self.port / "embedded/data"
        path.unlink()
        path.symlink_to(self.port / "galaxy.aarch64")
        with self.assertRaises(PermissionError):
            native.usb_content(self.source)
        path.unlink()
        path.write_bytes(b"fixture")
        # Recreated file must not inherit a developer umask of 0002.
        path.chmod(0o644)
        (self.port / "galaxy.aarch64").write_bytes(elf(2))
        with self.assertRaises(ValueError):
            native.usb_content(self.source)

    def test_pin_two_trees_stage_only_elf_and_state(self):
        tree, snapshot, variant = native.usb_content(self.source)
        personal = Mock()
        personal.load.side_effect = lambda state, **_: (state / "saves").mkdir(mode=0o700)
        with patch.object(native, "RUN_ROOT", self.root), patch.object(native, "ram_lane") as ram:
            with native.projection(tree, snapshot, variant, lambda: None,
                                   usb_state=(personal, (os.getuid(), os.getgid()))) as (lane, binds):
                self.assertEqual(len(binds), 2)
                self.assertTrue(all("BindReadOnlyPaths" in item for item in binds))
                self.assertEqual((lane / "galaxy.aarch64").read_bytes(),
                                 (self.port / "galaxy.aarch64").read_bytes())
                self.assertEqual(stat.S_IMODE((lane / "galaxy.aarch64").stat().st_mode), 0o555)
                self.assertEqual(list((lane / "gamedata").iterdir()), [])
                self.assertEqual((lane / "saves").resolve(), lane / "state/saves")
                ram.assert_called_once_with(lane)
            self.assertFalse(lane.exists())

    def test_selection_token_belongs_to_usb(self):
        a = native.entry("RMGE01-r0-s1", self.source.identity)
        self.assertNotEqual(a.key, native.entry("RMGE01-r0-s1", "usb-OTHER").key)
        self.assertNotEqual(a.key, native.entry("RMGE01-r0-s1").key)
        session = native.NativeSession((Mock(), {}), (Mock(), {}), "RMGE01-r0-s1", usb_source=self.source)
        self.assertEqual(next(iter(session.tokens)), sha(a.key.encode()))
        with self.assertRaises(PermissionError):
            session.attach_usb((), {"writable": {self.source.identity: str(self.volume)}})
        session.attach_usb((self.source,), {"writable": {self.source.identity: str(self.volume)}})
        path = self.root / "cred"
        path.write_text(json.dumps({"socket": native.SELECT_PREFIX+"a"*16,
                                   "secret": "b"*64, "variant": session.variant,
                                   "source": self.source.identity}))
        self.assertEqual(native.selection(path), a)

    def test_private_unit_only_state_rw(self):
        session = native.NativeSession((Mock(), {}), (Mock(), {}), "RMGE01-r0-s1", usb_source=self.source)
        platform = Mock()
        platform.root = Path("/storage/.kodi/addons/script.emuelec.masqelec")
        platform.runtime_options.return_value = ["--property=InaccessiblePaths=-/storage/.mnt",
                                                 "--property=ReadWritePaths=/run/masqelec-retro-runtime"]
        lane = Path("/run/masqelec-native-1234567890abcdef")
        session.start_native(platform, lane, ["--property=some-bind"])
        args = platform.call.call_args.args
        self.assertIn(f"--property=ReadWritePaths=/run/masqelec-retro-runtime {lane}/state", args)
        self.assertIn(f"--property=NoExecPaths={lane}/gamedata {lane}/embedded {lane}/state", args)
        self.assertIn("--property=InaccessiblePaths=-/storage/.mnt -/storage/roms -/var/media -/media", args)
        self.assertEqual(args[-2:], (str(lane), "usb"))

    def test_save_after_stop_preserves_pending_on_failure(self):
        session = native.NativeSession((Mock(), {}), (Mock(), {}), "RMGE01-r0-s1", usb_source=self.source)
        platform = Mock()
        platform.unit_status.return_value = ("inactive", "0")
        platform.property.return_value = "success"
        lane = self.root / "lane"
        lane.mkdir()
        (lane / "state").mkdir()
        personal = Mock()
        events = []
        @contextmanager
        def fake_projection(*args, **kwargs):
            yield lane, []
        with patch.object(native, "RUN_ROOT", self.root), patch.object(native, "projection", fake_projection), \
             patch.object(native, "frontend_identity", return_value=(1000, 1000)), \
             patch.object(session, "personal", return_value=personal), \
             patch.object(session, "check_preparing"), patch.object(session, "start_native"), \
             patch.object(native, "stop_game", side_effect=lambda *a: events.append("stop")):
            def failed(*args, **kwargs):
                self.assertIn("stop", events)
                self.assertTrue((lane / "unsaved-state").exists())
                raise OSError("USB full")
            personal.save.side_effect = failed
            self.assertFalse(session.play(platform, GALAXY_ID, session.variant, report=events.append))
            self.assertTrue((lane / "unsaved-state").exists())
            self.assertIn("SAVING_GAME", events)
            self.assertIn("FAILED", events)

    def test_interrupted_usb_backup_never_overwrites_active_saves(self):
        from zipfile import ZipFile
        from contextlib import nullcontext
        lane = self.root / "masqelec-native-1234567890abcdef"
        lane.mkdir()
        (lane/"state/saves").mkdir(parents=True)
        (lane/"state/saves/progress").write_bytes(b"USB progress")
        (lane/"unsaved-state").write_text(self.source.identity)
        parent = self.root / "internal"
        parent.mkdir(mode=0o700)
        fake_tree = Mock()
        fake_tree.open.side_effect = nullcontext
        with patch("profile_storage.PROFILE_PARENT", parent), \
             patch("profile_storage.private_parent"), patch.object(native, "TrustedTree", return_value=fake_tree):
            path = native.backup_pending_state(lane, "RMGE01-r0-s1")
            with ZipFile(path) as archive:
                self.assertEqual(archive.read("saves/progress"), b"USB progress")
            with self.assertRaises(FileExistsError):
                native.backup_pending_state(lane, "RMGE01-r0-s1")
            self.assertTrue((lane/"state/saves/progress").is_file())
            with ZipFile(path) as archive:
                self.assertEqual(archive.read("saves/progress"), b"USB progress")



class StateArchive(unittest.TestCase):
    def test_native_roundtrip_and_legacy_shader_exclusion(self):
        with tempfile.TemporaryDirectory() as area:
            root = Path(area)
            source, restored = root / "state", root / "restored"
            source.mkdir()
            restored.mkdir()
            for name in native.STATE_ROOTS:
                (source / name).mkdir()
                (source / name / "sample").write_bytes(name.encode())
            data = BytesIO()
            create_archive(data, source, roots=native.STATE_ROOTS)
            data.seek(0)
            restore_archive(data, restored, roots=native.STATE_ROOTS)
            self.assertEqual((restored / "shadercache/sample").read_bytes(), b"shadercache")
            legacy = BytesIO()
            create_archive(legacy, source)
            self.assertEqual(ZipFile(legacy).namelist(), ["saves/sample"])
            (source / "unrelated").mkdir()
            with self.assertRaises(ValueError):
                create_archive(BytesIO(), source, roots=native.STATE_ROOTS)

    def test_reject_foreign_root_and_link(self):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("foreign/data", b"fixture")
        data.seek(0)
        with tempfile.TemporaryDirectory() as area:
            root = Path(area)
            with self.assertRaises(ValueError):
                restore_archive(data, root, roots=native.STATE_ROOTS)
            (root / "saves").symlink_to("/tmp")
            with self.assertRaises(ValueError):
                create_archive(BytesIO(), root, roots=native.STATE_ROOTS)
