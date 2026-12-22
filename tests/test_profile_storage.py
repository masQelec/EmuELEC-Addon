"""Profile is moved into userdata without overwriting either profile."""
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import profile_storage as storage


class Migration(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.old = self.root / "old/data"
        self.old.mkdir(parents=True, mode=0o700)
        self.parent = self.root / "userdata/runtime"
        self.parent.mkdir(parents=True, mode=0o700)
        self.target = self.parent / "data"
        self.pending = self.parent / ".legacy-profile-pending"
        (self.old / ".emulationstation").mkdir(mode=0o700)
        (self.old / ".emulationstation/es_settings.cfg").write_text("theme=old")
        (self.old / "save.srm").write_bytes(b"save")

    def test_copy_preserves_existing_data_and_resumes(self):
        storage.copy_legacy(self.old, self.target, self.pending)
        self.assertEqual((self.target / "save.srm").read_bytes(), b"save")
        self.assertEqual((self.target / ".emulationstation/es_settings.cfg").read_text(), "theme=old")
        self.assertEqual((self.old / "save.srm").read_bytes(), b"save")
        inode = self.target.stat().st_ino
        storage.copy_legacy(self.old, self.target, self.pending)
        self.assertEqual(self.target.stat().st_ino, inode)
        (self.old / "save.srm").write_bytes(b"other")
        with self.assertRaises(RuntimeError):
            storage.copy_legacy(self.old, self.target, self.pending)
        self.assertEqual((self.target / "save.srm").read_bytes(), b"save")

    def test_never_overwrites_existing_profile(self):
        self.target.mkdir(mode=0o700)
        (self.target / "save.srm").write_bytes(b"new")
        with self.assertRaises(RuntimeError):
            storage.copy_legacy(self.old, self.target, self.pending)
        self.assertEqual((self.target / "save.srm").read_bytes(), b"new")

    def test_rejects_nested_mount(self):
        nested = SimpleNamespace(target=self.old / "saves")
        with patch.object(storage, "read_mounts", return_value=[nested]), self.assertRaises(PermissionError):
            storage.copy_legacy(self.old, self.target, self.pending)

    def test_copies_links_without_following_them(self):
        outside = self.root / "outside"
        outside.write_bytes(b"private external")
        (self.old / "link").symlink_to(outside)
        storage.copy_legacy(self.old, self.target, self.pending)
        self.assertTrue((self.target / "link").is_symlink())
        self.assertEqual(os.readlink(self.target / "link"), str(outside))

    def test_exact_unit_upgrade_preserves_legacy_and_never_stops_kodi(self):
        from contextlib import nullcontext
        units = self.root / "units"
        units.mkdir()
        control = self.root / "control"
        control.mkdir(mode=0o700)
        new_unit = f"RequiresMountsFor={self.parent}\nWhat={self.target}\n".encode()
        old_unit = new_unit.replace(str(self.parent).encode(), str(self.old.parent).encode())
        path = units / storage.MOUNT_UNIT
        path.write_bytes(old_unit)
        path.chmod(0o644)
        calls = []

        def call(*args, **kwargs):
            calls.append(args)
            return SimpleNamespace(stdout="active" if "kodi.service" in args else "inactive")

        empty = Mock()
        trust = Mock()
        trust.open.return_value = nullcontext()
        with patch.multiple(storage, PROFILE_PARENT=self.parent, PROFILE_DATA=self.target,
                            LEGACY_DATA=self.old, CONTROL=control, JOURNAL=self.root / "no-journal",
                            PRIVATE_DATA=self.root / "not-mounted"), \
                patch.object(storage, "private_parent"), patch.object(storage, "TrustedTree", return_value=trust):
            storage.migrate_mount(units, new_unit, call, verify_empty=empty)
            self.assertEqual(path.read_bytes(), new_unit)
            self.assertEqual((self.target / "save.srm").read_bytes(), b"save")
            self.assertTrue(self.old.exists())
            self.assertFalse(self.pending.exists())
            self.assertEqual(empty.call_count, len(storage.ACTIVE_UNITS))
            count = len(calls)
            storage.migrate_mount(units, new_unit, call, verify_empty=empty)
            self.assertEqual(len(calls), count)
        self.assertIn(("systemctl", "daemon-reload"), calls)
        self.assertFalse(any("stop" in args and "kodi.service" in args for args in calls))

    def test_unknown_unit_is_not_modified(self):
        units = self.root / "units"
        units.mkdir()
        path = units / storage.MOUNT_UNIT
        path.write_bytes(b"custom unit")
        call = Mock()
        with self.assertRaises(PermissionError):
            storage.migrate_mount(units, b"new", call, verify_empty=Mock())
        call.assert_not_called()
        self.assertEqual(path.read_bytes(), b"custom unit")

    def test_active_session_blocks_migration(self):
        call = Mock(return_value=SimpleNamespace(stdout="active"))
        with self.assertRaises(RuntimeError):
            storage.idle(call)
        self.assertFalse(any("stop" in args.args for args in call.call_args_list))

    def test_control_lock_rejects_symlink_and_insecure_mode(self):
        control = self.root / "control"
        control.mkdir(mode=0o700)
        with storage.control_lock(control):
            self.assertTrue((control / "session.lock").is_file())
            with self.assertRaises(BlockingIOError):
                with storage.control_lock(control):
                    pass
        (control / "session.lock").unlink()
        (control / "session.lock").symlink_to(self.old / "save.srm")
        with self.assertRaises(OSError):
            with storage.control_lock(control):
                pass
        control.chmod(0o755)
        with self.assertRaises(PermissionError):
            with storage.control_lock(control):
                pass

    def test_same_device_bind_is_detected_by_mountinfo(self):
        bound = SimpleNamespace(target=storage.PRIVATE_DATA)
        with patch.object(storage, "read_mounts", return_value=[bound]):
            self.assertIs(storage.private_mount(), bound)
        with patch.object(storage, "read_mounts", return_value=[bound, bound]):
            with self.assertRaises(PermissionError):
                storage.private_mount()
