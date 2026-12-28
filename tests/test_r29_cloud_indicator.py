"""Cloud identity is separate from editorial titles and local USB metadata."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as XML

from dispatcher import key_for, projection
from gaming_catalog import frontend_view, load_view
from library import Entry, combine
from test_navigation import GAME, LIBRARY
from test_r29_editorial_roles import mixed, navigation
import package as pkg

ROOT = Path(__file__).resolve().parents[1]


class CloudIndicator(unittest.TestCase):
    def test_cloud_status_does_not_change_canonical_title(self):
        nav = navigation({})
        value, _ = nav.document(Path("/run/view"))
        row = value["systems"]["gba"][GAME]
        self.assertEqual(row["title"], "Game")
        self.assertEqual(row["status"], "sin conexión")
        self.assertIsNone(row["strategy"])
        nav.storage = "UNVERIFIED"
        value, _ = nav.document(Path("/run/view"), can_resolve=True)
        row = value["systems"]["gba"][GAME]
        self.assertEqual(row["title"], "Game")
        self.assertEqual(row["status"], "")
        self.assertEqual(row["strategy"], "LOCAL_PREPARATION")

    def test_mixed_view_preserves_literal_editorial_title(self):
        pinned = mixed({})
        pinned.platforms["gba"][GAME]["metadata"]["title"] = "Game (GamingCloud)"
        row = frontend_view(pinned)["systems"]["gba"][GAME]
        self.assertEqual(row["title"], "Game (GamingCloud)")
        self.assertIn("sin conexión", row["status"])

    def test_only_cloud_entries_receive_internal_indicator(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            view, _ = navigation({}).document(root)
            path = root / "cloud.json"
            path.write_text(json.dumps(view))
            cloud, = combine((), cloud=load_view(path))
            usb = Entry("usb-A:gba/Game.gba", "gba", "Game", "usb-A",
                        root / "Game.gba", "LOCAL", True,
                        (("masqelecSource", "cloud"), ("masqelecStatus", "spoof")))
            projection((cloud, usb), root, root)
            games = {g.findtext("path"): g for g in
                     XML.parse(root / "catalog/gba/gamelist.xml").findall("game")}
            cloud_xml = games["./" + key_for(cloud) + ".game"]
            usb_xml = games["./" + key_for(usb) + ".game"]
            self.assertEqual(cloud.key, f"{LIBRARY}:gba:{GAME}")
            self.assertEqual(cloud_xml.findtext("name"), "Game")
            self.assertEqual(cloud_xml.findtext("masqelecSource"), "cloud")
            self.assertEqual(cloud_xml.findtext("masqelecStatus"), "sin conexión")
            self.assertEqual(usb_xml.findtext("name"), "Game")
            self.assertIsNone(usb_xml.find("masqelecSource"))
            self.assertIsNone(usb_xml.find("masqelecStatus"))

    def test_backward_compatible_status_and_malformed_status_rejected(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            view, _ = navigation({}).document(root)
            path = root / "cloud.json"
            row = view["systems"]["gba"][GAME]
            del row["status"]
            path.write_text(json.dumps(view))
            entry, = combine((), cloud=load_view(path))
            self.assertEqual(entry.cloud_status, "")
            for value in (None, 42, "x" * 257, "bad\x01"):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    row["status"] = value
                    path.write_text(json.dumps(view))
                    load_view(path)

    def test_patch_is_required_and_only_formats_projected_games(self):
        patch = "frontend-r29-cloud-indicator.patch"
        self.assertIn(patch, pkg.FRONTEND_PATCHES)
        source = (ROOT / "tools/src" / patch).read_text()
        for token in ("MASQELEC_KODIELEC_MODE", "MASQELEC_CATALOG",
                      "getSourceFileData()", "MasqelecSource", "MasqelecStatus",
                      'after.push_back(_U("\\uF0C2"))'):
            self.assertIn(token, source)
