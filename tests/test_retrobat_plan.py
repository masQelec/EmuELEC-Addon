"""Synthetic import planning: no source or cloud mutation."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = spec_from_file_location("retrobat_plan", Path(__file__).resolve().parents[1] / "tools/plan-retrobat.py")
mod = module_from_spec(spec)
spec.loader.exec_module(mod)


class RetroBatPlan(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.roms = self.root / "roms"
        self.roms.mkdir()

    def archive(self, system, name, members):
        folder = self.roms / system
        folder.mkdir(exist_ok=True)
        path = folder / name
        with zipfile.ZipFile(path, "w") as archive:
            for member in members:
                archive.writestr(member, b"synthetic")
        return path

    def test_select_single_and_link_metadata(self):
        src = self.archive("gba", "Demo.zip", ["cartridge.gba", "readme.url"])
        folder = src.parent
        (folder / "images").mkdir()
        (folder / "images/cover.png").write_bytes(b"synthetic")
        (folder / "gamelist.xml").write_text(
            '<gameList><game><path>./Demo.zip</path><name>Test</name>'
            '<image>./images/cover.png</image><video>./movie.mp4</video>'
            '</game><game><path>./missing.zip</path></game></gameList>')
        before = src.read_bytes()
        plan = mod.plan(self.root)
        self.assertEqual(len(plan["games"]), 1)
        self.assertEqual(plan["games"][0]["target"], "roms/gba/Demo.gba")
        self.assertEqual(plan["games"][0]["images"], {"cover": "images/cover.png"})
        self.assertEqual(plan["games"][0]["metadata"], {"name": "Test"})
        self.assertEqual(plan["systems"]["gba"]["gamelist_rows"], 2)
        self.assertEqual(src.read_bytes(), before)

    def test_system_reclassification_and_collision(self):
        self.archive("gamegear", "Demo.zip", ["demo.sms"])
        self.archive("mastersystem", "demo.zip", ["demo.sms"])
        self.archive("megadrive", "Test.zip", ["test.32x"])
        plan = mod.plan(self.root)
        self.assertEqual([x["target"] for x in plan["games"]], ["roms/sega32x/Test.32x"])
        self.assertEqual([x["reason"] for x in plan["held"]], ["destination_collision"] * 2)

    def test_reject_unsafe_and_ambiguous(self):
        self.archive("gba", "Unsafe.zip", ["../demo.gba"])
        self.archive("gba", "Multi.zip", ["a.gba", "b.gba"])
        self.archive("gba", "Patch.zip", ["a.gba", "a.ips"])
        self.archive("mame", "arcade.zip", ["a.rom"])
        plan = mod.plan(self.root)
        self.assertFalse(plan["games"])
        self.assertEqual({x["reason"] for x in plan["held"]},
                         {"zip_unsafe_member", "zip_no_unique_supported_rom",
                          "patch_requires_review", "arcade_romset_pending"})

    def test_nested_and_external_media(self):
        folder = self.roms / "nes"
        (folder / "sub").mkdir(parents=True)
        (folder / "sub" / "X.nes").write_bytes(b"synthetic")
        outside = self.root / "outside.png"
        outside.write_bytes(b"synthetic")
        (folder / "link.png").symlink_to(outside)
        (folder / "gamelist.xml").write_text(
            '<gameList><game><path>.\\sub\\X.nes</path><name>Test</name>'
            '<image>./link.png</image><marquee>../outside.png</marquee>'
            '</game></gameList>')
        row = mod.plan(self.root)["games"][0]
        self.assertEqual(row["target"], "roms/nes/X.nes")
        self.assertFalse(row["images"])
        self.assertEqual(row["metadata"]["name"], "Test")


if __name__ == "__main__":
    unittest.main()
