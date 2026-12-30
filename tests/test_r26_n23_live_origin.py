"""E3-A2 stable presentation, fresh launch route, and HOLD fixtures."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock
from xml.etree import ElementTree as XML

from library import Entry
from dispatcher import key_for, projection, select
from live_origin import projection as merged, resolve, origin_row
from native_session import NativeSession
from native_registry import GALAXY_ID, native_identity
from download_status import document
from test_r26_n23_native_catalog import VARIANT


class LiveOrigin(unittest.TestCase):
    def setUp(self):
        self.cloud = Entry("fixture:gba:game", "gba", "Title", "cloud", Path("/cloud"),
                           "REMOTE_READ", True, (("desc", "Editorial"),))
        self.usb = Entry("usb-a:gba/game.gba", "gba", "File", "usb-a", Path("/usb/game.gba"),
                         "LOCAL", True, (("favorite", "true"), ("playcount", "3")))
        self.other = replace(self.usb, key="usb-a:gba/other.gba", title="Other")
        self.aliases = [[key_for(self.cloud), key_for(self.usb)]]

    def test_same_marker_across_projection_and_fallback(self):
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            run = home / "run"
            run.mkdir()
            for rows, aliases, source in (((self.cloud, self.usb, self.other), self.aliases, "usb"),
                                          ((self.cloud, self.other), [], "cloud")):
                visible = merged(rows, aliases)
                self.assertIn(self.other, visible)
                self.assertEqual(len(visible), 2)
                projection(visible, run, home)
                game = next(g for g in XML.parse(run/"catalog/gba/gamelist.xml").findall("game")
                            if g.findtext("name") == "Title")
                self.assertEqual(game.findtext("path"), "./"+key_for(self.cloud)+".game")
                self.assertEqual(game.findtext("masqelecSource"), source)
                self.assertEqual(game.findtext("desc"), "Editorial")

    def test_fresh_alias_required_for_launch(self):
        self.assertEqual(resolve((self.cloud, self.usb), key_for(self.cloud), self.aliases),
                         (self.usb, self.cloud))
        for entries, aliases in (((self.cloud,), self.aliases),
                                 ((self.cloud, self.usb), []),
                                 ((self.cloud, replace(self.usb, system="nes")), self.aliases)):
            self.assertEqual(resolve(entries, key_for(self.cloud), aliases), (None, None))
        self.assertEqual(select((self.cloud,), key_for(self.cloud), mixed=True), self.cloud)

    def test_no_internal_save_fallback_for_completed_external_owner(self):
        from live_origin import require_external_route
        credential = {"external_state_required": [key_for(self.cloud)]}
        with self.assertRaisesRegex(PermissionError, "EXTERNAL_STATE_REQUIRED"):
            require_external_route(self.cloud, credential)
        require_external_route(self.usb, credential)
        require_external_route(self.cloud, {})
        require_external_route(self.cloud, None)

    def test_personal_adoption_never_overwrites_or_deletes(self):
        from cloud_personal import adopt_verified, load, store
        import json
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            adopt_verified(home, (self.cloud, self.usb), self.aliases)
            self.assertEqual(load(home)[key_for(self.cloud)]["favorite"], "true")
            path = store(home)
            value = json.loads(path.read_text())
            value["games"][key_for(self.cloud)]["favorite"] = "false"
            path.write_text(json.dumps(value))
            adopt_verified(home, (self.cloud, self.usb), self.aliases)
            self.assertEqual(load(home)[key_for(self.cloud)]["favorite"], "false")

    def test_native_fallback_only_for_exact_signed_identity(self):
        content = Mock()
        session = NativeSession((None,None),(content,None),VARIANT,
                                usb_source=SimpleNamespace(identity="usb-a"))
        nav = SimpleNamespace(native_binding=("game", (GALAXY_ID, VARIANT)))
        usb, = session.live_origin(nav)
        self.assertEqual(usb["source"], "usb")
        content.check_live.side_effect = PermissionError("removed")
        cloud, = session.live_origin(nav)
        self.assertEqual(cloud["source"], "cloud")
        self.assertEqual(cloud["status"], "native-hold")
        self.assertEqual(usb["token"], cloud["token"])
        self.assertEqual(session.live_origin(SimpleNamespace(native_binding=None)), ())
        self.assertEqual(session.live_origin(SimpleNamespace(native_binding=("game", (GALAXY_ID,"wrong")))), ())
        remote = Entry(native_identity(GALAXY_ID, VARIANT), "ports", "Fixture", "cloud",
                       Path("/cloud"), "CLOUD_RESOURCE_UNVERIFIED", False)
        with self.assertRaisesRegex(ValueError, "NATIVE_CLOUD_HOLD"):
            select((remote,), cloud["token"], mixed=True)

    def test_xml_origin_is_bounded_and_no_paths(self):
        # The existing status document accepts an empty inventory fixture.
        from unittest.mock import patch
        row = origin_row("gba", key_for(self.cloud), "usb")
        with patch("download_status.destinations", return_value={"usb": []}):
            root = XML.fromstring(document(object(), observed=1, origins=(row,)))
            self.assertEqual(root.find("origin").attrib, row)
            with self.assertRaises(ValueError):
                document(object(), observed=1, origins=(dict(row, system="../gba"),))
            with self.assertRaises(ValueError):
                document(object(), observed=1, origins=(row,)*130)
        self.assertIsNone(XML.fromstring(document(None, observed=1, origins=(row,))).find("origin"))
