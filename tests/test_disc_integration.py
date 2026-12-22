"""Disc catalog and portable PSP save regression checks."""
from pathlib import Path
from io import BytesIO
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from dispatcher import catalog_entries
from engines import DISC_SYSTEMS, REMOTE_SINGLE_FORMATS
from storage import Source
from usb_persistence import create_archive, restore_archive


class DiscIntegration(unittest.TestCase):
    def test_usb_disc_formats_and_optional_cores(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for folder, names in {"dc": ("game.chd", "game.zip", "game.gdi"),
                                  "playstationportable": ("game.iso", "game.cso", "game.zip")}.items():
                (root / folder).mkdir()
                for name in names:
                    (root / folder / name).touch()
            (root / "dc/game.gdi").write_text("3\n1 0 4 2352 track01.bin 0\n2 450 0 2352 track02.raw 0\n3 45000 4 2048 track03.bin 0\n")
            for name, size in (("track01.bin", 2352), ("track02.raw", 2352), ("track03.bin", 2048)):
                (root / "dc" / name).write_bytes(b"x" * size)
            (root / "dc/invalid.gdi").touch()
            source = Source("usb-a", root, True)
            self.assertEqual(catalog_entries((source,), {}, engine_records={}), ())
            records = {name: "pinned" for name in DISC_SYSTEMS.values()}
            entries = catalog_entries((source,), {}, engine_records=records)
            self.assertEqual({(entry.system, entry.path.suffix) for entry in entries},
                             {("dreamcast", ".chd"), ("dreamcast", ".gdi"), ("psp", ".iso"), ("psp", ".cso")})
            self.assertNotIn("invalid.gdi", {entry.path.name for entry in entries})
            for system in DISC_SYSTEMS:
                self.assertNotIn(system, REMOTE_SINGLE_FORMATS)

    def test_nested_psp_save_roundtrip(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            original, restored = root / "original", root / "restored"
            original.mkdir()
            restored.mkdir()
            save = original / "PSP/SAVEDATA/TEST00001/DATA.BIN"
            save.parent.mkdir(parents=True)
            save.write_bytes(b"synthetic save")
            archive = BytesIO()
            create_archive(archive, original)
            archive.seek(0)
            restore_archive(archive, restored)
            self.assertEqual((restored / save.relative_to(original)).read_bytes(), b"synthetic save")
