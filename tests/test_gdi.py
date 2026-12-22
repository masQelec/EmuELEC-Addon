"""Synthetic GDI dependency closure tests."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from library import references
from engines import SYSTEM_FORMATS, REMOTE_SINGLE_FORMATS


class GdiTests(unittest.TestCase):
    def test_tracks_and_rejections(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = SimpleNamespace(roms=root, library=None)
            disc = root / "game.gdi"
            rows = ['1 0 4 2352 track01.bin 0',
                    '2 450 0 2352 "track 02.raw" 0',
                    '3 45000 4 2048 track03.bin 0']
            for name, size in (("track01.bin", 2352), ("track 02.raw", 2352),
                               ("track03.bin", 2048)):
                (root / name).write_bytes(b"x" * size)
            def write(lines, count=3):
                disc.write_text(str(count) + "\n" + "\n".join(lines) + "\n")
            write(rows)
            self.assertEqual(len(references(source, disc)), 4)
            self.assertIn(".gdi", SYSTEM_FORMATS["dreamcast"])
            self.assertNotIn("dreamcast", REMOTE_SINGLE_FORMATS)
            for bad in (rows[:2], rows[:2] + [rows[2].replace("track03.bin", "../outside.bin")],
                        rows[:2] + [rows[2].replace("2048", "2352")],
                        rows[:2] + [rows[2].replace("track03.bin", "missing.bin")]):
                write(bad)
                with self.assertRaises((ValueError, OSError)):
                    references(source, disc)
            write(rows)
            (root / "track03.bin").unlink()
            (root / "track03.bin").symlink_to(root / "track01.bin")
            with self.assertRaises(ValueError):
                references(source, disc)
