"""Contract mapping and portable/local user state regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as XML

from dispatcher import key_for, projection, run_retroarch
from library import Entry
from cloud_personal import load, persist
from gaming_catalog import editorial, frontend_view
from usb_persistence import create_archive, restore_archive
from io import BytesIO


class CatalogPersonal(unittest.TestCase):
    def test_editorial_mapping_shared(self):
        row = dict(title="Game", genre="Strategy", developer="Dev", publisher="Pub",
                   region="EU", language="es", players=2, release_date="2003-06-24", rating=0.8)
        expected = editorial(row)
        self.assertEqual(expected["releasedate"], "20030624T000000")
        self.assertEqual(expected["players"], "2")
        self.assertEqual(expected["rating"], "0.8")
        pinned = SimpleNamespace(library="fixture", storage="UNVERIFIED", platforms={
            "gba": {"gc-"+"a"*32: {"metadata": row, "images": {}, "strategy": "REMOTE_READ",
                                   "availability": "UNVERIFIED"}}})
        self.assertEqual(frontend_view(pinned)["systems"]["gba"]["gc-"+"a"*32]["metadata"], expected)
        self.assertEqual(editorial({"release_date": "2023-02-29", "rating": True, "genre": 27}), {})

    def test_cloud_personal_survives_generation_and_usb_independent(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            run = home / "run"
            run.mkdir()
            entry = Entry("library:gba:gc-example", "gba", "Game", "cloud", Path("/unused"), "REMOTE_READ", True,
                          (("favorite", "false"),))
            projection([entry], run, home)
            xml = run / "catalog/gba/gamelist.xml"
            tree = XML.parse(xml)
            XML.SubElement(tree.getroot()[0], "favorite").text = "true"
            tree.write(xml)
            persist(home, [entry], run, key_for)
            self.assertEqual(load(home)[key_for(entry)], {"favorite": "true"})
            projection([entry], run, home)
            self.assertEqual(XML.parse(xml).findtext("game/favorite"), "true")
            broken = home / "personal/cloud-metadata.json"
            broken.write_text("invalid")
            usb = Entry("usb-a:gba:game", "gba", "USB", "usb-a", Path("/unused"), "USB", True)
            projection([usb], run, home)
            persist(home, [usb], run, key_for)
            self.assertEqual(XML.parse(xml).findtext("game/name"), "USB")
            self.assertEqual(broken.read_text(), "invalid")

    def test_usb_screenshots_travel_in_archive(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            scratch = home / "session"
            scratch.mkdir(mode=0o700)
            workspace = scratch / "game"
            workspace.mkdir(mode=0o700)
            def run(argv, **kwargs):
                cfg = Path(argv[argv.index("--appendconfig")+1]).read_text()
                self.assertIn(f'screenshot_directory = "{workspace}/screenshots"', cfg)
                (workspace/"screenshots"/"screen.png").write_bytes(b"fixture")
                return SimpleNamespace(returncode=0)
            run_retroarch([], None, workspace, {}, run, scratch, scratch, True, home=home)
            buf = BytesIO()
            create_archive(buf, workspace)
            other = scratch/"other"
            other.mkdir()
            buf.seek(0)
            restore_archive(buf, other)
            self.assertEqual((other/"screenshots"/"screen.png").read_bytes(), b"fixture")
            self.assertFalse((home/"screenshots").exists())
