"""R34 stable port history and bundled frontend audio contracts."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as XML

from dispatcher import completed_game, key_for, projection
from library import Entry
from native_library import local_entry, unify
from native_registry import GALAXY_ID, native_identity
from native_session import entry
from play_history import load
from test_r26_n23_native_catalog import VARIANT

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "tools/src/frontend-r34-history-audio.patch"


class R34(unittest.TestCase):
    def test_native_history_one_identity_all_origins_and_cancel(self):
        usb = local_entry(entry(VARIANT, "usb-a"), GALAXY_ID, VARIANT, "usb-a")
        local = local_entry(entry(VARIANT), GALAXY_ID, VARIANT)
        cloud = Entry(native_identity(GALAXY_ID, VARIANT), "ports", "Editorial",
                      "cloud", Path("/cloud"), "REMOTE_READ", True)
        with TemporaryDirectory() as work:
            home = Path(work)
            stable = key_for(usb)
            run = home / "run"
            run.mkdir()
            for code in (2, 1, -15):
                self.assertEqual(completed_game(home, cloud, code), code)
            self.assertEqual(load(home), {})
            for count, options in enumerate(((usb, local, cloud), (local, cloud), (cloud,)), 1):
                chosen, = unify(options)
                self.assertEqual(key_for(chosen), stable)
                self.assertEqual(completed_game(home, chosen, 0), 0)
                projection((chosen,), run, home)
                rows = XML.parse(run / "catalog/ports/gamelist.xml").getroot()
                row, = rows
                self.assertEqual(row.findtext("path"), "./" + stable + ".game")
                self.assertEqual(row.findtext("playcount"), str(count))
                self.assertRegex(row.findtext("lastplayed"), r"^\d{8}T\d{6}$")
            self.assertEqual(set(load(home)), {stable})
            completed_game(home, cloud, 2)
            self.assertEqual(load(home)[stable]["playcount"], "3")

    def test_collections_keep_scraper_ignore_but_include_projected_ports(self):
        patch = PATCH.read_text()
        self.assertIn('system->getName() == "ports"', patch)
        self.assertIn('file->getSystem()->getName() == "ports"', patch)
        self.assertIn('getExtension(file->getFileName()) == ".game"', patch)
        self.assertIn("PLATFORM_IGNORE", patch)
        self.assertIn('MASQELEC_KODIELEC_MODE', patch)

    def test_bundled_audio_manifest_and_budget(self):
        folder = ROOT / "addon/resources/retro-music"
        manifest = json.loads((folder / "manifest.json").read_text())
        paths = {str(p.relative_to(folder)) for p in folder.rglob("*.ogg")}
        self.assertEqual(paths, set(manifest["tracks"]))
        self.assertEqual(len(paths), 9)
        for family in ("8bit", "16bit", "32bit"):
            self.assertEqual(len(list((folder / family).glob("*.ogg"))), 3)
        size = 0
        for name, metadata in manifest["tracks"].items():
            data = (folder / name).read_bytes()
            self.assertTrue(data.startswith(b"OggS"))
            self.assertEqual(len(data), metadata["bytes"])
            self.assertEqual(hashlib.sha256(data).hexdigest(), metadata["sha256"])
            size += len(data)
        self.assertLess(size, 1024**2)

    def test_default_kodi_sounds_and_music_wiring(self):
        patch = PATCH.read_text()
        self.assertIn('resource.uisounds.kodi/resources/cursor.wav', patch)
        self.assertIn('base + "click.wav"', patch)
        self.assertIn('base + "back.wav"', patch)
        self.assertIn('audio.useFavoriteMusic', patch)
        self.assertIn('audio.thememusics', patch)
        self.assertIn('MASQELEC_RETRO_MUSIC', patch)
        self.assertIn('previousDirectory == mCurrentThemeMusicDirectory', patch)
        self.assertIn('export MASQELEC_RETRO_MUSIC="$root/resources/retro-music"',
                      (ROOT / "addon/runtime/frontend.sh").read_text())
