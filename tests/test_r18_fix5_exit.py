"""Check the per-session exit options and local save target."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from dispatcher import retroarch


class RetroArchExitTests(unittest.TestCase):
    def test_explicit_quit_preserves_the_local_save_and_normal_exit(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            workspace = home / "profile"
            workspace.mkdir(mode=0o700)

            def capture(command, **kwargs):
                appended = Path(command[command.index("--appendconfig") + 1])
                settings = appended.read_text()
                self.assertIn('input_menu_toggle_gamepad_combo = "4"', settings)
                self.assertIn('input_quit_gamepad_combo = "0"', settings)
                self.assertIn('quit_press_twice = "true"', settings)
                save = Path(command[command.index("--save") + 1])
                self.assertEqual(save, workspace / "game.srm")
                self.assertEqual(kwargs["env"]["MASQELEC_R23_MENU"], "1")
                self.assertIn('input_menu_toggle_btn = "255"', settings)
                self.assertFalse(kwargs["check"])
                return SimpleNamespace(returncode=0)

            self.assertEqual(retroarch(["retroarch"], None, workspace, home, {}, "pcsx", {}, capture), 0)
