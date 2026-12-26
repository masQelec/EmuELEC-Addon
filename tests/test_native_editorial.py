"""Optional metadata/art for authenticated native selection, not launch input."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as XML

import native_session as native
from dispatcher import key_for, projection
from native_registry import GALAXY_ID
from path_trust import descriptor_mount
from storage import Source


class NativeEditorial(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.volume = self.root / "volume"
        roms = self.volume / "emulators/roms"
        self.port = roms / "ports/smg"
        self.port.mkdir(parents=True)
        fd = os.open(self.volume, os.O_RDONLY | os.O_DIRECTORY)
        try:
            mount = descriptor_mount(fd)
        finally:
            os.close(fd)
        self.source = Source("usb-FIXTURE", roms, False, roms.parent, self.volume, mount)
        self.run = self.root / "run"
        self.run.mkdir(mode=0o700)
        self.credential = self.root / "credential"
        self.credential.write_text(json.dumps({
            "socket": native.SELECT_PREFIX + "a" * 16,
            "secret": "b" * 64, "variant": "RMGE01-r0-s1",
            "source": self.source.identity,
        }))
        self.gameinfo = self.port / "gameinfo.xml"
        # Deliberately adversarial metadata outside the allowed editorial fields.
        self.gameinfo.write_text(
            '<gameList><game><name>Super Mario Galaxy</name>'
            '<path>../../unauthorized.sh</path><command>unsafe</command>'
            '<desc>' + native.GALAXY_DESCRIPTION + '</desc>'
            '<releasedate>20071112T000000</releasedate>'
            '<developer>Nintendo EAD Tokyo</developer><publisher>Nintendo</publisher>'
            '<genre>Platformer</genre><image>/outside/cover.jpg</image>'
            '</game></gameList>', encoding="utf-8")
        self.cover = self.port / "cover.jpg"
        self.shot = self.port / "screenshot.jpg"
        self.cover.write_bytes(b"\xff\xd8\xffcover")
        self.shot.write_bytes(b"\xff\xd8\xffscreenshot")

    def selection(self):
        return native.selection(self.credential, available=(self.source,), runtime_dir=self.run)

    def test_projected_editorial_and_unchanged_token(self):
        original = native.selection(self.credential)
        enriched = self.selection()
        self.assertEqual(key_for(original), key_for(enriched))
        self.assertEqual(enriched.title, original.title)
        self.assertEqual(enriched.path, original.path)
        self.assertEqual(enriched.strategy, original.strategy)
        fields = dict(enriched.metadata)
        self.assertEqual(fields["desc"], native.GALAXY_DESCRIPTION_ES)
        self.assertEqual(fields["releasedate"], "20071112T000000")
        self.assertEqual(fields["developer"], "Nintendo EAD Tokyo")
        self.assertEqual(fields["publisher"], "Nintendo")
        self.assertEqual(fields["genre"], "Plataformas")
        self.assertNotIn("players", fields)
        self.assertNotIn("path", fields)
        self.assertNotIn("command", fields)
        for field, asset in (("image", self.cover), ("thumbnail", self.shot)):
            stage = Path(fields[field])
            self.assertEqual(stage.parent, self.run / "native-editorial")
            self.assertEqual(stage.read_bytes(), asset.read_bytes())
        projection((enriched,), self.run, self.root)
        row = XML.parse(self.run / "catalog/ports/gamelist.xml").find("game")
        self.assertEqual(row.findtext("path"), "./" + key_for(original) + ".game")
        self.assertEqual(row.findtext("image"), fields["image"])
        self.assertEqual(row.findtext("desc"), fields["desc"])
        self.assertIsNone(row.find("command"))

    def test_missing_optional_files_and_other_source(self):
        original = native.selection(self.credential)
        self.assertEqual(native.selection(self.credential, available=(), runtime_dir=self.run), original)
        for path in (self.gameinfo, self.cover, self.shot):
            path.unlink()
        self.assertEqual(self.selection(), original)

    def test_edited_description_without_cover_uses_screenshot(self):
        self.cover.unlink()
        self.gameinfo.write_text(
            '<gameList><game><name>Super Mario Galaxy</name>'
            '<desc>Mi propia descripción.</desc><releasedate>not-a-date</releasedate>'
            '</game></gameList>', encoding="utf-8")
        fields = dict(self.selection().metadata)
        self.assertEqual(fields["desc"], "Mi propia descripción.")
        self.assertEqual(fields["image"], fields["thumbnail"])
        self.assertNotIn("releasedate", fields)

    def test_invalid_xml_and_unsafe_images_are_optional(self):
        self.gameinfo.write_text(
            '<!DOCTYPE gameList [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
            '<gameList><game><name>Super Mario Galaxy</name><desc>&x;</desc></game></gameList>')
        outside = self.root / "outside.jpg"
        outside.write_bytes(b"\xff\xd8\xffoutside")
        self.cover.unlink()
        self.cover.symlink_to(outside)
        self.shot.write_bytes(b"not an image")
        self.assertEqual(dict(self.selection().metadata), {})
        self.cover.unlink()
        self.cover.write_bytes(b"\xff\xd8\xff" + b"x" * native.ARTWORK_LIMIT)
        self.assertEqual(dict(self.selection().metadata), {})
        self.cover.unlink()
        os.link(outside, self.cover)
        self.assertEqual(dict(self.selection().metadata), {})

    def test_named_row_required_and_fields_bounded(self):
        self.assertEqual(native.editorial_fields(GALAXY_ID, b"<gameList/>"), {})
        self.assertEqual(native.editorial_fields(
            GALAXY_ID, b"<gameList><game><name>Other</name><desc>wrong</desc></game></gameList>"), {})
        self.gameinfo.write_bytes(b"x" * (native.EDITORIAL_LIMIT + 1))
        fields = dict(self.selection().metadata)
        self.assertNotIn("desc", fields)
        self.assertIn("image", fields)
