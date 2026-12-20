"""Directed round trip over the existing dispatch path with synthetic USB data."""

from dataclasses import replace
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as XML

from r13.storage import Source
from r15.dispatch import catalog_entries, key_for, local_game, projection, usb_capabilities
from r15.usb_gamelist import reconcile
from r15.usb_persistence import Broker, Personal


class USBPersistence(unittest.TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)

    def test_sandbox_readonly_uses_only_admitted_write_capability(self):
        volume = self.root / "usb"
        volume.mkdir()
        source = Source("usb-FIXTURE", volume, True, volume, volume)
        credential = {"writable": {source.identity: str(volume)}}
        self.assertFalse(usb_capabilities((source,), credential)[0].readonly)
        self.assertTrue(usb_capabilities((source,), None)[0].readonly)
        self.assertTrue(usb_capabilities((source,), {"writable": {}})[0].readonly)
        self.assertTrue(usb_capabilities((source,), {"writable": {source.identity: "/other"}})[0].readonly)
        self.assertTrue(usb_capabilities((replace(source, readonly=False),), None)[0].readonly)

    def test_write_reload_and_hardware_profile_stays_local(self):
        marker = b"portable fixture"
        volume = self.root / "volume-a"
        library = volume / "emulators"
        (library / "roms/gba").mkdir(parents=True)
        rom = library / "roms/gba/same.gba"
        rom.touch()
        plan = {"platform": "Amlogic-ng.arm", "sha256": {}}
        for first in (True, False):
            with self.subTest(first=first):
                home = self.root / ("decoder-a" if first else "decoder-b")
                home.mkdir(mode=0o700)
                (home / "hardware.cfg").write_bytes(b"internal")
                runtime = self.root / "run"
                runtime.mkdir(mode=0o700, exist_ok=True)
                source = Source("usb-FIXTURE", volume / "emulators/roms", False,
                                volume / "emulators", volume)
                entry, = catalog_entries((source,), {})

                def engine(argv, *, cwd, env, check):
                    cfg = Path(argv[argv.index("--appendconfig") + 1]).read_text()
                    self.assertIn(f'screenshot_directory = "{cwd}/screenshots"', cfg)
                    self.assertEqual(env["HOME"], str(cwd))
                    for file in ("same.srm", "same.state", "screenshots/fixture.png",
                                 "game-profile.json"):
                        target = cwd / file
                        data = b'{"engine":"mgba"}' if file.endswith(".json") else marker
                        if first:
                            target.write_bytes(data)
                            target.chmod(0o600)
                        else:
                            self.assertEqual(target.read_bytes(), data)
                    return SimpleNamespace(returncode=0)

                with Broker(self.root / "broker.sock", (source,)) as credential, patch(
                        "r15.dispatch.artifacts", side_effect=lambda root, records, name, abi=None: root / name):
                    sandbox, = usb_capabilities((replace(source, readonly=True),), credential)
                    self.assertFalse(sandbox.readonly)
                    self.assertEqual(local_game(entry, sandbox, home, self.root, plan, {},
                                                run=engine, runtime_dir=runtime, usb_credential=credential), 0)
                self.assertEqual(list(home.iterdir()), [home / "hardware.cfg"])
                self.assertEqual(list(runtime.iterdir()), [])
                latest = self.root / "volume-b"
                if first:
                    os.rename(volume, latest)
                    volume = latest
        self.assertEqual(len(list(volume.glob("emulators/personal/emuelec-v1/usb-FIXTURE/gba/*.zip"))), 1)
        self.assertEqual((volume / "emulators/roms/gba/same.gba").read_bytes(), b"")

    def test_rejects_stale_snapshot_and_symlink_without_replacing_files(self):
        volume = self.root / "usb"
        library = volume / "emulators"
        roms = library / "roms"
        roms.mkdir(parents=True)
        source = Source("usb-FIXTURE", roms, False, library, volume)
        workspace = self.root / "state"
        workspace.mkdir()
        (workspace / "game.srm").write_bytes(b"first")
        with Broker(self.root / "broker.sock", (source,)) as credential:
            writers = [Personal(credential, source.identity, "gba", "a" * 64) for _ in range(2)]
            for writer in writers:
                writer.load(workspace)
            writers[0].save(workspace)
            (workspace / "game.srm").write_bytes(b"stale")
            with self.assertRaises((ValueError, OSError)):
                writers[1].save(workspace)
            target, = library.rglob("*.zip")
            target.rename(self.root / "escaped.zip")
            target.symlink_to(self.root / "escaped.zip")
            with self.assertRaises(ValueError):
                writers[1].load(workspace)
            self.assertTrue(target.is_symlink())

    def test_native_gamelist_roundtrip_and_artwork(self):
        volume = self.root / "volume"
        library = volume / "emulators"
        roms = library / "roms"
        directory = roms / "gba"
        directory.mkdir(parents=True)
        game = directory / "fixture.gba"
        game.touch()
        gamelist = directory / "gamelist.xml"
        gamelist.write_text(
            "<gameList><!--existing--><game><path>./fixture.gba</path><name>Antes</name>"
            "<desc>Descripción</desc><unknown>Conservar</unknown></game></gameList>",
            encoding="utf-8")
        source = Source("usb-FIXTURE", roms, False, library, volume)
        entries = catalog_entries((source,), {})
        runtime = self.root / "runtime"
        runtime.mkdir()
        projection(entries, runtime, self.root)
        stage = runtime / "r15-catalog/gba"
        (stage / "images").mkdir()
        asset = stage / "images/scraper-output.png"
        asset.write_bytes(b"\x89PNG\r\n\x1a\n" + b"synthetic artwork")
        xml = XML.parse(stage / "gamelist.xml")
        row = xml.getroot()[0]
        row.find("name").text = "Editado"
        for field, value in {"favorite": "true", "playcount": "4", "image": str(asset),
                             "video": "/ignored"}.items():
            XML.SubElement(row, field).text = value
        xml.write(stage / "gamelist.xml", encoding="utf-8")
        with Broker(self.root / "broker.sock", (source,)) as credential:
            reconcile(entries, (source,), runtime, credential, key_for)
            personal = Personal(credential, source.identity, "gba", key_for(entries[0]))
            with self.assertRaisesRegex(ValueError, "comandos nuevos"):
                personal.gamelist(b"<gameList><game><command>fixture</command></game></gameList>",
                                  hashlib.sha256(gamelist.read_bytes()).hexdigest())
        updated = XML.parse(gamelist).getroot()[0]
        self.assertEqual(updated.findtext("path"), "./fixture.gba")
        self.assertEqual(updated.findtext("name"), "Editado")
        self.assertEqual(updated.findtext("desc"), "Descripción")
        self.assertEqual(updated.findtext("unknown"), "Conservar")
        self.assertIsNone(updated.find("video"))
        self.assertEqual((directory / updated.findtext("image")).read_bytes(), asset.read_bytes())
        self.assertIn("<!--existing-->", gamelist.read_text())
        relocated = self.root / "new-decoder"
        volume.rename(relocated)
        library = relocated / "emulators"
        reconnected = Source(source.identity, library / "roms", True, library, relocated)
        entry, = catalog_entries((reconnected,), {})
        self.assertEqual(entry.title, "Editado")
        self.assertEqual(dict(entry.metadata)["favorite"], "true")
        self.assertEqual(dict(entry.metadata)["playcount"], "4")
        self.assertTrue(Path(dict(entry.metadata)["image"]).is_relative_to(relocated))
