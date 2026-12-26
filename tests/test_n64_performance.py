"""N64 performance defaults, persistence and isolation (no physical renderer)."""
from io import BytesIO
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dispatcher import N64_DEFAULT_OPTIONS, n64_core_options, retroarch
from usb_persistence import create_archive, restore_archive


class N64Profile(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.workspace = self.home / "game"
        self.workspace.mkdir(mode=0o700)

    def test_seed_exact_options_and_keep_existing_user_choices(self):
        options = n64_core_options(self.workspace, self.home)
        self.assertEqual(options.read_text(), N64_DEFAULT_OPTIONS)
        self.assertEqual(options.stat().st_mode & 0o777, 0o600)
        self.assertEqual(dict(line.split(" = ") for line in options.read_text().splitlines()),
                         {"mupen64plus-43screensize": '"320x240"',
                          "mupen64plus-169screensize": '"640x360"',
                          "mupen64plus-EnableNativeResFactor": '"1"',
                          "mupen64plus-HybridFilter": '"False"'})
        personal = 'mupen64plus-43screensize = "640x480"\n'
        options.write_text(personal)
        self.assertEqual(n64_core_options(self.workspace, self.home).read_text(), personal)
        self.assertEqual(options.read_text(), personal)

    def test_refuse_symlink_hardlink_and_public_options(self):
        path = self.workspace / "retroarch-core-options.cfg"
        target = self.home / "external"
        target.write_text("unchanged")
        target.chmod(0o600)
        path.symlink_to(target)
        with self.assertRaises(OSError):
            n64_core_options(self.workspace, self.home)
        path.unlink()
        os.link(target, path)
        with self.assertRaises(ValueError):
            n64_core_options(self.workspace, self.home)
        path.unlink()
        path.write_text("unchanged")
        path.chmod(0o666)
        with self.assertRaises(ValueError):
            n64_core_options(self.workspace, self.home)
        self.assertEqual(target.read_text(), "unchanged")
        self.assertEqual(path.read_text(), "unchanged")

    def test_refuse_cross_mount(self):
        with patch("dispatcher.descriptor_mount", side_effect=[2, 1]):
            with self.assertRaises(ValueError):
                n64_core_options(self.workspace, self.home)
        self.assertFalse((self.workspace / "retroarch-core-options.cfg").exists())

    def test_shared_dispatch_uses_options_only_for_n64(self):
        # Both cloud (approved_bios) and LOCAL/USB use retroarch().
        for engine, portable, approved_bios in (
                ("mupen64plus-next", False, ()),
                ("mupen64plus-next", True, None),
                ("mupen64plus-next", False, None),
                ("fceumm", False, None),
                ("pcsx", False, ())):
            with self.subTest(engine=engine, portable=portable, approved_bios=approved_bios):
                workspace = Path(tempfile.mkdtemp(dir=self.home))
                def run(command, **_kwargs):
                    extra = Path(command[command.index("--appendconfig")+1]).read_text()
                    options = workspace / "retroarch-core-options.cfg"
                    if engine == "mupen64plus-next":
                        self.assertIn(f'core_options_path = "{options}"', extra)
                        self.assertEqual(options.read_text(), N64_DEFAULT_OPTIONS)
                    else:
                        self.assertNotIn("core_options_path", extra)
                        self.assertFalse(options.exists())
                    self.assertIn('video_fullscreen = "true"', extra)
                    self.assertIn('aspect_ratio_index = "24"', extra)
                    self.assertIn('config_save_on_exit = "false"', extra)
                    self.assertEqual(command[command.index("--save")+1], str(workspace / "game.srm"))
                    return SimpleNamespace(returncode=0)
                self.assertEqual(retroarch(["retroarch"], workspace / "game.rom", workspace,
                                          self.home, {}, engine, {}, run, portable=portable,
                                          approved_bios=approved_bios), 0)

    def test_usb_archive_carries_user_n64_options_and_saves(self):
        options = n64_core_options(self.workspace, self.home)
        personal = 'mupen64plus-HybridFilter = "True"\n'
        options.write_text(personal)
        (self.workspace / "game.srm").write_bytes(b"fixture")
        archive = BytesIO()
        create_archive(archive, self.workspace)
        target = self.home / "restored"
        target.mkdir(mode=0o700)
        archive.seek(0)
        restore_archive(archive, target)
        self.assertEqual(n64_core_options(target, self.home).read_text(), personal)
        self.assertEqual((target / "game.srm").read_bytes(), b"fixture")
