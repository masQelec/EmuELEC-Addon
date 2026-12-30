"""E3-A synthetic source switches; no real media or device."""
from dataclasses import replace
import hashlib
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from dispatcher import key_for, projection, select
from library import Entry, combine, replace_game
from native_library import bind_catalog, external_personal, legacy_token, local_entry, navigation_game, unify
from native_registry import GALAXY_ID, native_identity
from native_session import entry
from download_catalog import Installed, merge
from test_r26_n23_native_catalog import VARIANT, LIBRARY

class Library(unittest.TestCase):
    def setUp(self):
        self.identity = native_identity(GALAXY_ID, VARIANT)
        self.usb = local_entry(entry(VARIANT, "usb-a"), GALAXY_ID, VARIANT, "usb-a")
        self.local = local_entry(entry(VARIANT), GALAXY_ID, VARIANT)
        self.cloud = Entry(self.identity, "ports", "Editorial", "cloud", Path("/cloud"),
                           "CLOUD_RESOURCE_UNVERIFIED", False, (("desc", "Cloud"),),
                           cloud_status="HOLD")
        self.rom = Entry("usb-a:nes/one.nes", "nes", "One", "usb-a", Path("/one"),
                         "LOCAL", True)

    def test_priority_stable_key_and_backend(self):
        for choices, expected in (((self.cloud, self.local, self.usb), self.usb),
                                  ((self.cloud, self.local), self.local),
                                  ((self.cloud,), self.cloud)):
            actual = unify((self.rom, *choices))
            self.assertEqual(len(actual), 2)
            self.assertIs(actual[0], self.rom)
            self.assertEqual(actual[1].source, expected.source)
            self.assertEqual(actual[1].strategy, expected.strategy)
            self.assertEqual(key_for(actual[1]), key_for(self.usb))
            self.assertEqual(legacy_token(actual[1]), legacy_token(expected))
            self.assertEqual(actual[1].title, "Editorial")
        self.assertNotEqual(legacy_token(self.usb), key_for(self.usb))
        with self.assertRaises(ValueError):
            select((self.cloud,), key_for(self.cloud), mixed=True)
        self.assertEqual(select((self.usb,), key_for(self.usb)), self.usb)

    def test_ambiguity_and_variant(self):
        other = local_entry(entry(VARIANT, "usb-b"), GALAXY_ID, VARIANT, "usb-b")
        with self.assertRaises(ValueError):
            unify((self.usb, other))
        with self.assertRaises(ValueError):
            unify((replace(self.cloud, available=True),))
        eu = local_entry(entry("RMGP01-r0-s1"), GALAXY_ID, "RMGP01-r0-s1")
        self.assertEqual(len(unify((eu, self.usb, self.cloud))), 2)

    def test_projection_same_marker_and_source_indicators(self):
        import xml.etree.ElementTree as ET
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            run = home / "run"
            run.mkdir()
            for item, source in ((self.usb,"usb"),(self.cloud,"cloud")):
                projection(unify((item,)), run, home)
                node = ET.parse(run/"catalog/ports/gamelist.xml").find("game")
                self.assertEqual(node.findtext("path"), "./"+key_for(self.usb)+".game")
                self.assertEqual(node.findtext("masqelecSource"), source)
                self.assertEqual(len(list((run/"catalog/ports").glob("*.game"))), 1)

    def test_history_alias_preserves_previous_owner_record(self):
        from play_history import adopt, load, record
        from datetime import datetime
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            old, stable = legacy_token(self.usb), key_for(self.usb)
            record(home, old, {}, now=datetime(2026, 12, 30))
            adopt(home, ((stable, old),))
            self.assertEqual(load(home)[stable], load(home)[old])
            record(home, stable, {}, now=datetime(2026, 12, 30, 1))
            adopt(home, ((stable, old),))
            self.assertEqual(load(home)[stable]["playcount"], "2")
            self.assertEqual(load(home)[old]["playcount"], "1")

    def test_stale_usb_credential_does_not_override_cloud(self):
        import json
        from native_session import selection, SELECT_PREFIX
        with tempfile.TemporaryDirectory() as tmp:
            credential = Path(tmp) / "credential"
            credential.write_text(json.dumps({"socket":SELECT_PREFIX+"a"*16,
                                   "secret":"b"*64,"variant":VARIANT,"source":"usb-a"}))
            self.assertIsNone(selection(credential, stable=True))
            readonly = SimpleNamespace(identity="usb-a",volume=Path(tmp),mount_id=1,readonly=True)
            self.assertIsNone(selection(credential, available=(readonly,), stable=True))
            admitted = SimpleNamespace(identity="usb-a",volume=Path(tmp),mount_id=1,readonly=False)
            self.assertEqual(selection(credential, available=(admitted,), stable=True), self.usb)

    def test_state_owner_uses_existing_usb_archive_not_content_origin(self):
        credential = {"secret":"secret", "writable":{"usb-a":"/fixture"}}
        personal = external_personal(credential, "usb-a", GALAXY_ID, VARIANT)
        self.assertEqual(personal.key["token"], legacy_token(self.usb))
        for owner in (None, "usb-b", "local"):
            with self.assertRaises(PermissionError):
                external_personal(credential, owner, GALAXY_ID, VARIANT)

    def test_single_row_delta_stale_rejected(self):
        before = (self.rom, self.cloud)
        after = replace_game(before, (self.cloud,), self.usb)
        self.assertIs(after[0], self.rom)
        self.assertIs(after[1], self.usb)
        self.assertEqual(replace_game(after, (self.usb,), self.cloud), before)
        with self.assertRaises(ValueError):
            replace_game(after, (self.cloud,), self.local)
        with self.assertRaises(ValueError):
            replace_game(before, (self.rom,), self.usb)

    def test_native_session_accepts_stable_ui_and_legacy_broker_keys(self):
        from native_session import NativeSession
        owner = SimpleNamespace(identity="usb-a")
        session = NativeSession((None,None),(None,None),VARIANT,usb_source=owner)
        self.assertEqual(session.tokens[key_for(self.usb)], (GALAXY_ID, VARIANT))
        self.assertEqual(session.tokens[legacy_token(self.usb)], (GALAXY_ID, VARIANT))

    def test_ordinary_merge_still_preserves_other_games(self):
        remote = Entry("cloud:nes:gc", "nes", "Remote", "cloud", Path("/remote"), "REMOTE_READ", True)
        result, aliases = merge((self.cloud, remote), Installed(self.rom, remote.key, "rev"),
                                authenticated_revision="rev")
        self.assertEqual(result[0], self.cloud)
        self.assertEqual(aliases, {remote.key:self.rom.key})


class Binding(unittest.TestCase):
    def test_projection_only_accepts_exact_binding(self):
        from native_cloud_catalog import Catalog
        from cloud_navigation import Navigation
        from gaming_mixed import canonical
        from native_cloud_catalog import sha
        game = navigation_game(LIBRARY, GALAXY_ID, VARIANT)
        rev = "a"*64
        row = dict(platform="ports",format="native",title="Fixture",description="",images={},
                   availability="UNVERIFIED",resource_revision=rev)
        index = dict(schema="gaming-navigation/1",library=LIBRARY,games={game:row})
        raw = canonical(index)
        manifest = dict(schema=index["schema"],library=LIBRARY,revision=17,bytes=len(raw),generation=sha(raw))
        nav = Navigation(None,dict(version=index["schema"],result="OK",storage="UNVERIFIED",
                                   view=dict(manifest=manifest,index=index)))
        catalog=Catalog(b"",nav.generation,GALAXY_ID,"Fixture",VARIANT,rev,"fixture",1,
                        SimpleNamespace(library=LIBRARY))
        nav.native_binding = bind_catalog(nav,catalog)
        doc,_ = nav.document(Path("/fixture"),can_resolve=True,remote=True)
        view = SimpleNamespace(library=LIBRARY,systems={"ports":{"games":doc["systems"]["ports"]}},
                               directory=Path("/fixture"))
        actual, = combine((),view,cloud_available=True)
        self.assertEqual(actual.key,native_identity(GALAXY_ID,VARIANT))
        self.assertFalse(actual.available)
        self.assertEqual(actual.strategy,"CLOUD_RESOURCE_UNVERIFIED")
        with self.assertRaises(ValueError):
            bind_catalog(nav,replace(catalog,revision="b"*64))
        nav.native_binding = None
        doc,_=nav.document(Path("/fixture"),can_resolve=True,remote=True)
        self.assertNotIn("ports",doc["systems"])
