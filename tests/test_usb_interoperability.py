import tempfile
import unittest
from pathlib import Path
from storage import Source
from library import combine

class PortableUSBTests(unittest.TestCase):
    def test_alias_nested_rom_and_native_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            roms = root / "roms"
            platform = roms / "genesis"
            nested = platform / "collection"
            nested.mkdir(parents=True)
            game = nested / "Game.md"
            game.touch()
            (platform / "images").mkdir()
            (platform / "images" / "cover.png").touch()
            (platform / "gamelist.xml").write_text(
                '<gameList><game><path>./collection/Game.md</path><name>Game title</name>'
                '<image>./images/cover.png</image></game></gameList>')
            (platform / "escape").symlink_to(root, target_is_directory=True)
            source = Source("usb-TEST", roms, False, volume=root)
            entry, = combine((source,))
            self.assertEqual(entry.system, "megadrive")
            self.assertEqual(entry.key, "usb-TEST:genesis/collection/Game.md")
            self.assertEqual(entry.title, "Game title")
            self.assertEqual(dict(entry.metadata)["image"], str(platform / "images/cover.png"))
    def test_canonical_directory_precedes_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("megadrive", "genesis"):
                (root / name).mkdir()
                (root / name / "game.md").touch()
            source = Source("usb-TEST", root, False)
            entry, = combine((source,))
            self.assertEqual(entry.path.parent, root / "megadrive")
