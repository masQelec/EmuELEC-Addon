import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as XML

from storage import Source
from presentation import defaults, selected_language
from dispatcher import catalog_entries, key_for, local_game, projection


class USBMetadata(unittest.TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)

    def library(self, location, identity, title):
        library = self.root / location / "emulators"
        games = library / "roms/gba"
        (games / "images").mkdir(parents=True)
        (games / "Niñez (Europa).gba").write_bytes(b"fixture")
        (games / "images/cover.png").write_bytes(b"art fixture")
        (games / "images/logo.png").symlink_to(self.root / "external.png")
        document = (f"<gameList><game><path>./Niñez (Europa).gba</path><name>{title}</name>"
                    "<desc>Descripción</desc><favorite>true</favorite><playcount>8</playcount>"
                    "<image>./images/cover.png</image><marquee>./images/logo.png</marquee>"
                    "<thumbnail>../../external.png</thumbnail><video>./images/video.mp4</video>"
                    "<command>untrusted</command></game></gameList>")
        (games / "gamelist.xml").write_text(document, encoding="utf-8")
        return Source(identity, library / "roms", True, library), document

    def test_portable_names_metadata_and_distinct_usb_identities(self):
        self.root.joinpath("external.png").touch()
        alpha, original = self.library("before", "usb-a", "Partida A")
        beta, _ = self.library("other", "usb-b", "Partida B")
        first = catalog_entries((alpha, beta), {})
        self.assertEqual([entry.title for entry in first], ["Partida A", "Partida B"])
        self.assertNotEqual(key_for(first[0]), key_for(first[1]))
        proofs = {"identity_proofs": [{"source": source.identity, "path": "gba/Niñez (Europa).gba",
                                       "identity": "same-edition"} for source in (alpha, beta)]}
        self.assertEqual(catalog_entries((alpha, beta), proofs), first)
        run = self.root / "run"
        run.mkdir()
        projection(first, run, self.root)
        systems = XML.parse(run / "catalog-systems.cfg").getroot()
        self.assertEqual([node.findtext("name") for node in systems], ["gba"])
        self.assertEqual(systems[0].findtext("theme"), "gba")
        self.assertEqual(systems[0].findtext("extension"), ".game")
        rows = XML.parse(run / "catalog/gba/gamelist.xml").getroot()
        game = rows[0]
        self.assertEqual(game.findtext("path"), f"./{key_for(first[0])}.game")
        self.assertIn("USB de solo lectura, sin guardado", game.findtext("name"))
        self.assertEqual(game.findtext("image"), str(alpha.roms / "gba/images/cover.png"))
        self.assertEqual(game.findtext("desc"), "Descripción")
        self.assertEqual(game.findtext("favorite"), "true")
        self.assertEqual(game.findtext("playcount"), "8")
        for field in ("marquee", "thumbnail", "video", "command"):
            self.assertIsNone(game.find(field))
        self.assertEqual((alpha.roms / "gba/gamelist.xml").read_text(), original)
        os.rename(self.root / "before", self.root / "after")
        moved = self.root / "after/emulators"
        reconnected, = catalog_entries((Source(alpha.identity, moved / "roms", True, moved),), {})
        self.assertEqual(key_for(first[0]), key_for(reconnected))
        self.assertEqual(dict(reconnected.metadata)["image"], str(moved / "roms/gba/images/cover.png"))

    def test_bad_metadata_keeps_the_rom_available(self):
        alpha, _ = self.library("before", "usb-a", "Partida")
        (alpha.roms / "gba/gamelist.xml").write_text("<invalid")
        entry, = catalog_entries((alpha,), {})
        self.assertTrue(entry.available)
        self.assertEqual(entry.title, "Niñez (Europa)")
        self.assertEqual(entry.metadata, ())

    def test_readonly_launch_discards_transient_save_and_never_uses_internal_userdata(self):
        source, _ = self.library("before", "usb-a", "Partida")
        entry, = catalog_entries((source,), {})
        home, runtime = self.root / "private", self.root / "runtime"
        home.mkdir(mode=0o700)
        runtime.mkdir(mode=0o700)
        calls = []

        def launch(argv, *, cwd, env, check):
            save = Path(argv[argv.index("--save") + 1])
            self.assertTrue(save.is_relative_to(runtime))
            self.assertFalse(save.is_relative_to(home))
            save.write_bytes(b"fixture")
            calls.append(save)
            return SimpleNamespace(returncode=0)

        with patch("dispatcher.artifacts", side_effect=lambda root, records, name, abi=None: root / name):
            self.assertEqual(local_game(entry, source, home, self.root,
                                        {"platform": "Amlogic-ng.arm", "sha256": {}}, {},
                                        run=launch, runtime_dir=runtime), 0)
        self.assertEqual(len(calls), 1)
        self.assertFalse(calls[0].exists())
        self.assertEqual(list(home.iterdir()), [])


class Presentation(unittest.TestCase):
    def test_native_defaults_keep_subsequent_language_and_theme_changes(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            addon = root / "addon"
            theme = addon / "bin/themes/emuelec-ligero"
            theme.mkdir(parents=True)
            (theme / "theme.xml").touch()
            home = root / "home"
            home.mkdir(mode=0o700)
            defaults(home, addon)
            ini = home / ".emulationstation/emulationstation.ini"
            settings = home / ".emulationstation/es_settings.cfg"
            self.assertIn(f"system.themes={addon}/bin/themes", ini.read_text())
            self.assertEqual((home / "prototype.conf").read_text().strip(), "system.language=es_ES")
            self.assertEqual(selected_language(home), "es_ES")
            setting = XML.parse(settings).getroot().find("string")
            self.assertEqual(setting.attrib, {"name": "ThemeSet", "value": "emuelec-ligero"})
            chosen = '<config><string name="ThemeSet" value="emuelec-contraste"/></config>'
            settings.write_text(chosen)
            (home / "prototype.conf").write_text("system.language=fr_FR\n")
            defaults(home, addon)
            self.assertEqual(settings.read_text(), chosen)
            self.assertEqual((home / "prototype.conf").read_text(), "system.language=fr_FR\n")
            self.assertEqual(selected_language(home), "fr_FR")
