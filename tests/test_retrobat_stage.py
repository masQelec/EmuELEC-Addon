from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = spec_from_file_location("retrobat_stage", Path(__file__).resolve().parents[1] / "tools/stage-retrobat.py")
mod = module_from_spec(spec)
spec.loader.exec_module(mod)


class StageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / "source"
        self.platform = self.root / "roms/gba"
        self.platform.mkdir(parents=True)
        self.source = self.platform / "Demo.zip"
        with zipfile.ZipFile(self.source, "w") as archive:
            archive.writestr("game.gba", b"fixture")
        (self.platform / "cover.png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
        (self.platform / "gamelist.xml").write_text(
            '<gameList><game><path>./Demo.zip</path><name>Test</name>'
            '<image>./cover.png</image><thumbnail>./cover.png</thumbnail><rating>0.5</rating>'
            '<releasedate>20000102T000000</releasedate><playcount>99</playcount>'
            '</game></gameList>')
        self.plan = mod.audit.plan(self.root)
        self.out = self.work / "staging"

    def test_stage_integrity_and_separate_editorial(self):
        import json
        before = self.source.read_bytes()
        manifest = mod.stage(self.root, self.plan, self.out)
        self.assertEqual((self.out / "library/roms/gba/Demo.gba").read_bytes(), b"fixture")
        self.assertEqual(manifest["counts"]["unique_images"], 1)
        self.assertEqual(manifest["counts"]["games"], 1)
        index = json.loads((self.out / "editorial/index.json").read_text())
        row = index["games"]["roms/gba/Demo.gba"]
        self.assertEqual(row["metadata"], {"title": "Test", "rating": 0.5,
                                           "release_date": "2000-01-02"})
        self.assertEqual(row["images"]["cover"], row["images"]["screenshot"])
        self.assertEqual(self.source.read_bytes(), before)
        with self.assertRaises(ValueError):
            mod.stage(self.root, self.plan, self.out)

    def test_changed_plan_rolls_back(self):
        self.plan["games"][0]["bytes"] += 1
        with self.assertRaises(ValueError):
            mod.stage(self.root, self.plan, self.out)
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.work.glob(".retrobat-stage-*")))

    def test_refuses_untrusted_target_and_source_output(self):
        self.plan["games"][0]["target"] = "../outside.gba"
        with self.assertRaises(ValueError):
            mod.stage(self.root, self.plan, self.out)
        self.assertFalse((self.work / "outside.gba").exists())
        with self.assertRaises(ValueError):
            mod.stage(self.root, self.plan, self.root / "staging")


if __name__ == "__main__":
    unittest.main()
