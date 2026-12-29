from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import os
import unittest
from dataclasses import replace
from xml.etree import ElementTree as XML

from download_personal import Alias, Save, choose_sram, seed_sram, read_sram, prove
from download_catalog import Installed, refresh
from dispatcher import projection, key_for
from library import Entry
from storage import Source
from path_trust import descriptor_mount
import test_download_protocol as fixture_module


class Identity(unittest.TestCase):
    def test_signed_manual_identity_and_changed_content(self):
        # Reuse the actual Ed25519 contract fixture without registering its
        # TestCase a second time in unittest discovery.
        fixture_module.Contract.setUpClass()
        fixture = fixture_module.Contract("test_signed_manifest_and_exact_range")
        try:
            fixture.setUp()
            with TemporaryDirectory() as temp:
                root = Path(temp)
                rom = root / "gba" / "renamed.gba"
                rom.parent.mkdir()
                rom.write_bytes(fixture.data)
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    source = Source("local", root, False, mount_id=descriptor_mount(fd))
                    entry = Entry("local:gba/renamed.gba", "gba", "Title", "local", rom, "LOCAL", True)
                    options = dict(revalidate=lambda: True, key_reader=fixture.public.read_bytes)
                    alias = prove(fixture.manifest, entry, source, fd, **options)
                    self.assertEqual(alias.local_key, entry.key)
                    self.assertEqual(alias.remote_key, f"{fixture.manifest.plan.library}:gba:{fixture.manifest.plan.game}")
                    rom.write_bytes(b"x" * len(fixture.data))
                    with self.assertRaises(ValueError):
                        prove(fixture.manifest, entry, source, fd, **options)
                    with self.assertRaises(PermissionError):
                        prove(fixture.manifest, entry, source, fd, **(options | {"revalidate": lambda: False}))
                finally:
                    os.close(fd)
        finally:
            fixture_module.Contract.tearDownClass()


class Personal(unittest.TestCase):
    def setUp(self):
        self.alias = Alias("cloud:game", "usb-a:game", "a"*64, "b"*64)
        self.engine = "mgba"
        self.key = self.alias.local_key
        self.remote = Save(self.alias.remote_key, self.engine, b"old")
        self.local = Save(self.key, self.engine, b"local")

    def choose(self, primary, alternatives):
        return choose_sram(self.alias, primary, alternatives, engine=self.engine, selected_key=self.key)

    def test_primary_wins_without_overwriting_other(self):
        self.assertEqual(self.choose(self.local, [self.remote]), ("PRIMARY", b"local"))

    def test_missing_primary_fallback_and_conflict(self):
        self.assertEqual(self.choose(None, [self.remote]), ("FALLBACK", b"old"))
        self.assertEqual(self.choose(None, [self.remote, replace(self.remote, data=b"different")]), ("CONFLICT", None))
        self.assertEqual(self.choose(None, []), ("EMPTY", None))

    def test_wrong_identity_or_engine(self):
        for other in (replace(self.remote, engine="gpsp"), replace(self.remote, key="other"), self.local):
            with self.assertRaises(ValueError):
                self.choose(None, [other])

    def test_seed_never_replaces_primary_or_legacy(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                seed_sram(fd, data=b"save", staged_gba=True)
                self.assertEqual((path/"content.srm").read_bytes(), b"save")
                with self.assertRaises(FileExistsError):
                    seed_sram(fd, data=b"other")
                self.assertFalse((path/"game.srm").exists())
                self.assertEqual(read_sram(fd, key=self.key, engine=self.engine),
                                 Save(self.key, self.engine, b"save"))
                (path/"game.srm").write_bytes(b"conflict")
                (path/"game.srm").chmod(0o600)
                with self.assertRaises(ValueError):
                    read_sram(fd, key=self.key, engine=self.engine)
            finally:
                os.close(fd)


class Refresh(unittest.TestCase):
    def test_only_affected_system_and_focus(self):
        with TemporaryDirectory() as temp:
            home = Path(temp)
            run = home/"run"
            run.mkdir()
            remote = Entry("lib:gba:game", "gba", "Cloud title", "cloud", home/"a", "REMOTE_READ", True)
            local = Entry("usb-a:gba/game.gba", "gba", "Game", "usb-a", home/"b", "LOCAL", True)
            other = Entry("usb-a:nes/other.nes", "nes", "Other", "usb-a", home/"c", "LOCAL", True)
            rows = (remote, other)
            projection(rows, run, home)
            untouched = run/"catalog/nes/gamelist.xml"
            before = untouched.stat().st_ino, untouched.read_bytes()
            installed = Installed(local, remote.key, "a"*64)
            new, focus = refresh(rows, installed, run, home, authenticated_revision="a"*64,
                                 frontend_stopped=lambda: True, commit_personal=lambda: rows,
                                 still_admitted=lambda: True)
            self.assertEqual(focus, {key_for(remote): key_for(local)})
            self.assertEqual({r.key for r in new}, {local.key, other.key})
            self.assertEqual((untouched.stat().st_ino, untouched.read_bytes()), before)
            tree = XML.parse(run/"catalog/gba/gamelist.xml")
            self.assertEqual(tree.findtext("game/path"), "./"+key_for(local)+".game")
            self.assertEqual(tree.findtext("game/masqelecSource"), "usb")
            with self.assertRaises(PermissionError):
                refresh(rows, installed, run, home, authenticated_revision="a"*64,
                        frontend_stopped=lambda: False, commit_personal=lambda: self.fail("commit"),
                        still_admitted=lambda: True)
