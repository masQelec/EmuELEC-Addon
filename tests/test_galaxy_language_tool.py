"""Non-destructive, explicit Galaxy USB language change."""
from io import BytesIO
import importlib.util
from pathlib import Path
import unittest
from zipfile import ZipFile

spec = importlib.util.spec_from_file_location("language_tool", Path(__file__).resolve().parents[1] / "tools/set-galaxy-usb-spanish.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class GalaxyLanguageTool(unittest.TestCase):
    def test_change_only_language(self):
        old = b"star_bit_reach=2\r\nlanguage=0\r\ndisplay=x\n"
        self.assertEqual(tool.spanish(old), (0, old.replace(b"language=0", b"language=1")))
        self.assertEqual(tool.spanish(b"language=1\n"), (1, b"language=1\n"))
        self.assertEqual(tool.spanish(b"setting=x"), (None, b"setting=x\nlanguage=1\n"))

    def test_ambiguous_language_rejected(self):
        for raw in (b"language=0\nlanguage=2\n", b"language=x\n"):
            with self.assertRaises(ValueError):
                tool.spanish(raw)

    def test_zip_preserves_state_and_shaders(self):
        original, revised = BytesIO(), BytesIO()
        with ZipFile(original, "w") as archive:
            archive.writestr(tool.SETTINGS, b"pointer_speed=2\nlanguage=0\n")
            archive.writestr("saves/options.txt", b"display=auto\nlanguage=1\n")
            archive.writestr("saves/data/GameData.bin", b"save")
            archive.writestr("shadercache/cache", b"shader")
        backed = original.getvalue()
        self.assertEqual(tool.rewrite(original, revised), (0, True))
        self.assertEqual(original.getvalue(), backed)
        with ZipFile(revised) as archive:
            self.assertEqual(archive.read(tool.SETTINGS), b"pointer_speed=2\nlanguage=1\n")
            self.assertEqual(archive.read("saves/options.txt"), b"display=auto\nlanguage=1\n")
            self.assertEqual(archive.read("saves/data/GameData.bin"), b"save")
            self.assertEqual(archive.read("shadercache/cache"), b"shader")
        self.assertEqual(tool.rewrite(revised, BytesIO()), (1, False))

    def test_migrate_snapshot_with_only_legacy_options(self):
        original, revised = BytesIO(), BytesIO()
        with ZipFile(original, "w") as archive:
            archive.writestr("saves/options.txt", b"display=auto\nlanguage=1\n")
            archive.writestr("saves/data/GameData.bin", b"save")
        self.assertEqual(tool.rewrite(original, revised), (None, True))
        with ZipFile(revised) as archive:
            self.assertEqual(archive.read(tool.SETTINGS), b"language=1\n")
            self.assertEqual(archive.read("saves/options.txt"), b"display=auto\nlanguage=1\n")
            self.assertEqual(archive.read("saves/data/GameData.bin"), b"save")

    def test_reject_foreign_members(self):
        original = BytesIO()
        with ZipFile(original, "w") as archive:
            archive.writestr("saves/../bad", b"bad")
        with self.assertRaises(ValueError):
            tool.rewrite(original, BytesIO())
