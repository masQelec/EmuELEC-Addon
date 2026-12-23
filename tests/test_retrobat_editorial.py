from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import hashlib
import json
import stat
import os
import tempfile
import unittest

spec = spec_from_file_location("prepare_editorial", Path(__file__).resolve().parents[1] / "tools/prepare-retrobat-editorial.py")
mod = module_from_spec(spec)
spec.loader.exec_module(mod)


class EditorialPreparation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.editorial = self.root / "editorial"
        (self.editorial / "media").mkdir(parents=True)
        self.output = self.root / "output"
        self.path = "roms/gba/Demo.gba"
        self.key = "gc-" + "a"*32
        self.mapping = {"library": "12345678-1234-4234-8234-123456789abc",
                        "generation": "b"*64, "games": {
                            self.path: {"gc_id": self.key, "resource_revision": "c"*64}}}
        self.data = b"\x89PNG\r\n\x1a\nsynthetic"
        self.sha = hashlib.sha256(self.data).hexdigest()
        (self.editorial / "media" / self.sha).write_bytes(self.data)
        (self.editorial / "media" / self.sha).chmod(0o600)
        self.row = {"metadata": {"title": "Demo"}, "images": {"cover": {
            "type": "image/png", "bytes": len(self.data), "sha256": self.sha}}}

    def write(self, rows):
        (self.editorial / "index.json").write_text(json.dumps({
            "schema": "retrobat-editorial/1", "games": rows}))
        (self.editorial / "index.json").chmod(0o600)

    def test_prepares_verified_path_free_batch(self):
        self.write({self.path: self.row, "roms/gba/Other.gba": self.row})
        old = os.umask(0)
        try:
            report = mod.prepare(self.editorial, self.mapping, self.output)
        finally:
            os.umask(old)
        self.assertEqual(report["matched"], 1)
        self.assertEqual(report["unmatched"], ["roms/gba/Other.gba"])
        self.assertFalse(report["published"])
        folder = self.output / report["batches"][0]["sha256"]
        raw = (folder / "editorial.json").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), folder.name)
        self.assertEqual(set(json.loads(raw)["games"]), {self.key})
        media = folder / "gaming" / "media" / "sha256" / self.sha[:2] / self.sha
        self.assertEqual(media.read_bytes(), self.data)
        self.assertFalse((folder / "media").exists())
        for path in [self.output, *self.output.rglob("*")]:
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700 if path.is_dir() else 0o600)

    def test_corrupt_media_rolls_back(self):
        self.write({self.path: self.row})
        (self.editorial / "media" / self.sha).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            mod.prepare(self.editorial, self.mapping, self.output)
        self.assertFalse(self.output.exists())

    def test_duplicate_identity_rejected(self):
        other = "roms/gba/Other.gba"
        self.mapping["games"][other] = self.mapping["games"][self.path]
        self.write({self.path: self.row, other: self.row})
        with self.assertRaises(ValueError):
            mod.prepare(self.editorial, self.mapping, self.output)
        self.assertFalse(self.output.exists())
