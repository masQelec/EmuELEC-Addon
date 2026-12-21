"""Align the brokered GBA's observed save basename with the launch arguments."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from dispatcher import run_retroarch, broker_gba_save_paths


class PortableGbaSave(unittest.TestCase):
    def test_existing_content_save_is_loaded_and_preserved(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            (home / "content.srm").write_bytes(b"existing-sram")
            (home / "content.state").write_bytes(b"existing-state")
            (home / "game.srm").write_bytes(b"legacy-sram")
            def launch(argv, **kwargs):
                save = Path(argv[argv.index("--save") + 1])
                state = Path(argv[argv.index("--savestate") + 1])
                self.assertEqual(save, home / "content.srm")
                self.assertEqual(save.read_bytes(), b"existing-sram")
                self.assertEqual(state.read_bytes(), b"existing-state")
                save.write_bytes(b"updated-sram")
                return SimpleNamespace(returncode=0)
            self.assertEqual(run_retroarch(["retroarch"], home/"content.gba", home, {},
                                           launch, home, home, True), 0)
            self.assertEqual((home / "content.srm").read_bytes(), b"updated-sram")
            self.assertEqual((home / "game.srm").read_bytes(), b"legacy-sram")
            # Exercise the actual archive serialization on a second temporary workspace.
            from io import BytesIO
            from usb_persistence import create_archive, restore_archive
            data = BytesIO()
            create_archive(data, home)
            with TemporaryDirectory() as second:
                new_home = Path(second)
                restore_archive(data, new_home)
                def reload(argv, **kwargs):
                    save = Path(argv[argv.index("--save") + 1])
                    self.assertEqual(save.read_bytes(), b"updated-sram")
                    return SimpleNamespace(returncode=0)
                self.assertEqual(run_retroarch(["retroarch"], new_home/"content.gba", new_home, {},
                                               reload, new_home, new_home, True), 0)

    def test_legacy_is_copied_not_moved_or_overwritten(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            legacy = {"game.srm": b"sram", "game.state": b"slot0", "game.state1": b"slot1"}
            for name, value in legacy.items():
                (home / name).write_bytes(value)
            broker_gba_save_paths(home)
            for name, value in legacy.items():
                self.assertEqual((home / name).read_bytes(), value)
                self.assertEqual((home / name.replace("game", "content", 1)).read_bytes(), value)
            (home / "content.srm").write_bytes(b"new")
            broker_gba_save_paths(home)
            self.assertEqual((home / "content.srm").read_bytes(), b"new")

    def test_other_content_retains_existing_save_contract(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            def launch(argv, **kwargs):
                self.assertEqual(Path(argv[argv.index("--save") + 1]), home / "game.srm")
                return SimpleNamespace(returncode=0)
            self.assertEqual(run_retroarch(["retroarch"], home/"other.nes", home, {},
                                         launch, home, home, True), 0)
