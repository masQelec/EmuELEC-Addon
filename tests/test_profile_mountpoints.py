"""Fresh StateDirectory must not depend on systemd-created public parents."""
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from r14.profiles import prepare_collection_mountpoints


class Mountpoints(unittest.TestCase):
    def test_creates_private_ancestors_and_preserves_existing_profile(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            prepare_collection_mountpoints(root)
            profile = root / ".emulationstation"
            collections = profile / "collections"
            for path in (profile, collections):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
                self.assertEqual(path.stat().st_uid, root.stat().st_uid)
            config = profile / "es_settings.cfg"
            config.write_text("existing")
            prepare_collection_mountpoints(root)
            self.assertEqual(config.read_text(), "existing")

    def test_repairs_only_the_observed_root_owned_mountpoint_layout(self):
        from types import SimpleNamespace
        with TemporaryDirectory() as work:
            root = Path(work)
            profile = root / ".emulationstation"
            profile.mkdir(mode=0o755)
            collections = profile / "collections"
            collections.mkdir(mode=0o755)
            root_inode = root.stat().st_ino
            owner = (root.stat().st_uid, root.stat().st_gid)
            real_fstat = os.fstat

            def fstat(fd):
                info = real_fstat(fd)
                if info.st_ino == root_inode:
                    return info
                return SimpleNamespace(st_mode=info.st_mode, st_uid=0, st_gid=0)

            with patch("r14.profiles.os.fstat", fstat), patch("r14.profiles.os.fchown") as chown:
                prepare_collection_mountpoints(root)
            if owner != (0, 0):
                self.assertEqual(chown.call_count, 2)
                self.assertTrue(all(call.args[1:] == owner for call in chown.call_args_list))
            for path in (profile, collections):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)

    def test_rejects_symlink_without_modifying_destination(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            external = root / "outside"
            external.mkdir()
            (root / ".emulationstation").symlink_to(external, target_is_directory=True)
            with self.assertRaises(OSError):
                prepare_collection_mountpoints(root)
            self.assertEqual(list(external.iterdir()), [])

    def test_rejects_unexpected_mountpoint_content(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            profile = root / ".emulationstation"
            profile.mkdir(mode=0o755)
            config = profile / "es_settings.cfg"
            config.write_text("existing")
            with self.assertRaises(PermissionError):
                prepare_collection_mountpoints(root)
            self.assertEqual(stat.S_IMODE(profile.stat().st_mode), 0o755)
            self.assertEqual(config.read_text(), "existing")

    def test_rejects_nested_mount(self):
        with TemporaryDirectory() as work, patch("r14.profiles.descriptor_mount", side_effect=[1, 2]):
            with self.assertRaises(PermissionError):
                prepare_collection_mountpoints(Path(work))
