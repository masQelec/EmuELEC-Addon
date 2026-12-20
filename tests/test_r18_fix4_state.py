"""Directed negative cases for the managed DynamicUser alias."""
from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from r13.path_trust import Mount
from r14 import profiles


class StateDirectoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.alias = base / "masqelec_retro"
        self.home = base / "private/masqelec_retro"
        self.storage = base / "storage"
        self.home.mkdir(mode=0o700, parents=True)
        self.storage.mkdir()
        self.alias.symlink_to("private/masqelec_retro")
        self.profile = self.home / "sources.json"
        self.profile.write_text('{"local_root":"/storage/roms"}')
        self.profile.chmod(0o600)
        self.mounts = [
            Mount(1, 0, "7:0", "/", Path("/"), "squashfs", True, True),
            Mount(2, 1, "8:3", "/", self.storage, "ext4", True, False),
            Mount(3, 1, "8:3", "/.kodi/userdata/addon_data/script.emuelec.masqelec/runtime/data", self.home, "ext4", False, False),
        ]

    def check_alias(self):
        # The guest test exercises actual root-owned links and mounts. The lab test
        # substitutes the topology to exercise each rejection independently.
        with patch.multiple(profiles, STATE_ALIAS=self.alias, PRIVATE_STATE=self.home, STORAGE=self.storage), \
                patch.object(profiles, "read_mounts", return_value=self.mounts), \
                patch.object(profiles, "check_node"), \
                patch.object(profiles, "mount_at", side_effect=lambda path:
                             {Path("/"): 1, self.storage: 2, self.home: 3}[path]), \
                patch.object(Path, "lstat", autospec=True, side_effect=self.root_owned_link):
            return profiles.state_directory(self.alias)

    def root_owned_link(self, path):
        st = self.real_lstat(path)
        if path != self.alias:
            return st
        fields = list(st)
        fields[4] = 0
        return os.stat_result(fields)

    real_lstat = staticmethod(Path.lstat)

    def test_exact_systemd_alias_and_mount(self):
        self.assertEqual(self.check_alias(), self.home)
        with patch.multiple(profiles, STATE_ALIAS=self.alias, PRIVATE_STATE=self.home):
            self.assertEqual(profiles.state_path(self.alias / "sources.json", self.home), self.profile)

    def test_alternate_or_arbitrary_symlink_rejected(self):
        other = self.home.parent / "other"
        other.mkdir(mode=0o700)
        self.alias.unlink()
        self.alias.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "StateDirectory alias"):
            self.check_alias()
        with self.assertRaisesRegex(ValueError, "escapes"):
            profiles.state_directory(self.alias)

    def test_stacked_mount_wrong_bind_source_and_read_only_rejected(self):
        legitimate = self.mounts[-1]
        cases = (self.mounts + [replace(legitimate, mount_id=4)],
                 self.mounts[:2] + [replace(legitimate, root="/different/data")],
                 self.mounts[:2] + [replace(legitimate, readonly=True)])
        for mounts in cases:
            with self.subTest(mounts=mounts):
                self.mounts = mounts
                with self.assertRaisesRegex(ValueError, "DynamicUser state mount"):
                    self.check_alias()

    def test_profile_requires_private_file_on_state_mount(self):
        self.assertEqual(profiles.read_profile(self.profile, self.home)["local_root"], "/storage/roms")
        self.profile.chmod(0o640)
        with self.assertRaisesRegex(ValueError, "Insecure"):
            profiles.read_profile(self.profile, self.home)
        self.profile.chmod(0o600)
        with patch.object(profiles, "mount_at", side_effect=lambda path: 8 if path == self.home else 9):
            with self.assertRaisesRegex(ValueError, "crossed"):
                profiles.read_profile(self.profile, self.home)
        target = self.home / "other"
        self.profile.rename(target)
        self.profile.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "Insecure"):
            profiles.read_profile(self.profile, self.home)
