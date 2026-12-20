"""Regression checks for registry-driven direct ROM policy."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from engines import REMOTE_SINGLE_FORMATS, SYSTEM_ENGINES, LIBRETRO
from remote_content import remote_path


class RemoteFormats(unittest.TestCase):
    def test_registry(self):
        for system, formats in REMOTE_SINGLE_FORMATS.items():
            self.assertTrue(formats <= {x[1:] for x in LIBRETRO[SYSTEM_ENGINES[system][0]][1]})
        self.assertIn("gb", REMOTE_SINGLE_FORMATS)
        self.assertIn("gg", REMOTE_SINGLE_FORMATS["gamegear"])
        self.assertNotIn("gg", REMOTE_SINGLE_FORMATS["megadrive"])
        self.assertNotIn("cue", REMOTE_SINGLE_FORMATS["psx"])
        self.assertNotIn("arcade", REMOTE_SINGLE_FORMATS)

    def test_paths(self):
        self.assertEqual(remote_path("/storage/emulators/roms/gb/Test.gb", "gb").suffix, ".gb")
        for path in ("/storage/emulators/roms/gb/../gba/Test.gb",
                     "/storage/emulators/roms/gb/Test.gba",
                     "/storage/emulators/roms/gbc/Test.gb",
                     "/tmp/Test.gb"):
            with self.assertRaises(ValueError):
                remote_path(path, "gb")


if __name__ == "__main__":
    unittest.main()
