import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import iconic_theme


class IconicThemeTests(unittest.TestCase):
    def test_import_and_digest(self):
        with tempfile.TemporaryDirectory() as work:
            archive = Path(work) / "theme.zip"
            with ZipFile(archive, "w") as out:
                out.writestr("original/theme.xml", "<theme/>")
                out.writestr("original/assets/logo.svg", "<svg/>")
                out.writestr("original/snes/theme.xml", "<theme/>")
            with self.assertRaises(ValueError):
                list(iconic_theme.assets(archive))
            with patch.object(iconic_theme, "SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()):
                self.assertEqual(dict(iconic_theme.assets(archive)), {
                    "bin/themes/iconic-es/theme.xml": b"<theme/>",
                    "bin/themes/iconic-es/assets/logo.svg": b"<svg/>",
                    "bin/themes/iconic-es/snes/theme.xml": b"<theme/>"})

    def test_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            archive = Path(work) / "theme.zip"
            with ZipFile(archive, "w") as out:
                out.writestr("original/theme.xml", "<theme/>")
                out.writestr("original/../escape", "bad")
            with patch.object(iconic_theme, "SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()):
                with self.assertRaises(ValueError):
                    list(iconic_theme.assets(archive))
