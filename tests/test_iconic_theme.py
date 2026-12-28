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
                with self.assertRaises(KeyError):
                    list(iconic_theme.assets(archive))

    def test_complete_fixture(self):
        from io import BytesIO
        from PIL import Image
        with tempfile.TemporaryDirectory() as work:
            archive = Path(work) / "theme.zip"
            image = BytesIO()
            Image.new("RGBA", (486, 188)).save(image, format="WEBP")
            with ZipFile(archive, "w") as out:
                out.writestr("original/theme.xml", "<theme><variables/></theme>")
                out.writestr("original/assets/logo.svg", "<svg/>")
                out.writestr("original/_inc/fonts/ChangaOne-Italic.ttf", b"fixture font")
                for key in iconic_theme._COLLECTIONS:
                    out.writestr(f"original/_inc/logos/{key}.webp", image.getvalue())
                    out.writestr(f"original/_inc/metadata/{key}.xml",
                                 "<theme><variables><systemName>Original</systemName></variables></theme>")
            with patch.object(iconic_theme, "SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()), \
                 patch.object(iconic_theme, "spanish_logo", return_value=image.getvalue()) as render:
                result = dict(iconic_theme.assets(archive))
            self.assertEqual(render.call_count, 3)
            prefix = "bin/themes/iconic-es/"
            self.assertEqual(result[prefix + "assets/logo.svg"], b"<svg/>")
            for key, (title, _) in iconic_theme._COLLECTIONS.items():
                self.assertIn(title.encode(), result[prefix + f"_inc/metadata/{key}.xml"])
                self.assertIn(b"<systemReleaseYear>0</systemReleaseYear>", result[prefix + f"_inc/metadata/{key}.xml"])
                self.assertEqual(result[prefix + f"_inc/logos/{key}.webp"], image.getvalue())
                self.assertEqual(result[prefix + f"_inc/logos/es/{key}.webp"], image.getvalue())

    def test_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            archive = Path(work) / "theme.zip"
            with ZipFile(archive, "w") as out:
                out.writestr("original/theme.xml", "<theme/>")
                out.writestr("original/../escape", "bad")
            with patch.object(iconic_theme, "SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()):
                with self.assertRaises(ValueError):
                    list(iconic_theme.assets(archive))
