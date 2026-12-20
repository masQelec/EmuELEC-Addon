"""Portable collection projection and the native editor's sparse XML output."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as XML

from storage import Source
from dispatcher import catalog_entries, key_for, projection
from usb_collections import load, persist, project
from usb_gamelist import reconcile
from usb_persistence import Broker


class NativeUSBData(unittest.TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)

    def source(self, name):
        volume = self.root / name
        library = volume / "emulators"
        (library / "roms/gba").mkdir(parents=True)
        (library / "roms/gba/same.gba").touch()
        return Source("usb-" + name, library / "roms", False, library, volume)

    def test_collection_members_stay_on_their_own_usb(self):
        left, right = self.source("LEFT"), self.source("RIGHT")
        run = self.root / "run"
        native = run / "collections"
        native.mkdir(parents=True)
        entries = catalog_entries((left, right), {})
        first, second = map(key_for, entries)
        project(entries, (left, right), run, native, key_for)
        config = native / "custom-Sin conexión.cfg"
        paths = lambda token: str(run / f"catalog/gba/{token}.game")
        config.write_text("\n".join((paths(first), paths(second), "/outside/file.game")) + "\n")
        with Broker(self.root / "broker.sock", (left, right)) as credential:
            persist(entries, (left, right), run, native, credential, key_for)
        for source, token in ((left, first), (right, second)):
            names, _ = load(source)
            self.assertEqual(names, {"Sin conexión": [token]})
            persisted, = source.volume.rglob("collections.json")
            self.assertNotIn(b".game", persisted.read_bytes())
        moved = self.root / "new-usb-location"
        left.volume.rename(moved)
        left = replace(left, readonly=True, volume=moved, library=moved / "emulators",
                       roms=moved / "emulators/roms")
        relocated_run = self.root / "second-run"
        detached = relocated_run / "collections"
        detached.mkdir(parents=True)
        entries = catalog_entries((left,), {})
        project(entries, (left,), relocated_run, detached, key_for)
        displayed = detached / config.name
        self.assertEqual(displayed.read_text(), str(relocated_run / f"catalog/gba/{first}.game") + "\n")
        displayed.unlink()
        persist(entries, (left,), relocated_run, detached, {}, key_for)
        self.assertEqual(load(left)[0], {"Sin conexión": [first]})
        self.assertEqual(load(right)[0], {"Sin conexión": [second]})

    def test_native_editor_can_clear_default_fields_and_preserve_unmanaged_xml(self):
        source = self.source("USB")
        gamelist = source.roms / "gba/gamelist.xml"
        gamelist.write_text(
            "<gameList><game><path>./same.gba</path><name>Antes</name><favorite>true</favorite>"
            "<desc>Texto anterior</desc><manual>./contrato.pdf</manual></game></gameList>",
            encoding="utf-8")
        run = self.root / "run"
        run.mkdir()
        entries = catalog_entries((source,), {})
        projection(entries, run, self.root)
        staged = run / "catalog/gba/gamelist.xml"
        root = XML.Element("gameList")
        edit = XML.SubElement(root, "game")
        XML.SubElement(edit, "path").text = str(staged.parent / (key_for(entries[0]) + ".game"))
        XML.SubElement(edit, "name").text = "Después"
        staged.write_bytes(XML.tostring(root, encoding="utf-8"))
        with Broker(self.root / "broker.sock", (source,)) as credential:
            reconcile(entries, (source,), run, credential, key_for)
        game = XML.parse(gamelist).getroot().find("game")
        self.assertEqual(game.findtext("name"), "Después")
        self.assertIsNone(game.find("favorite"))
        self.assertIsNone(game.find("desc"))
        self.assertEqual(game.findtext("manual"), "./contrato.pdf")
