from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as XML

from dispatcher import completed_game, key_for, projection
from library import Entry
from play_history import load, record, store
from usb_gamelist import changes


def game(source, key, *, metadata=(), strategy="LOCAL", readonly=False):
    return Entry(key, "gba", "Same title", source, Path("/unused"), strategy,
                 True, metadata, readonly=readonly)


class PlayHistory(unittest.TestCase):
    def test_cloud_usb_local_and_native_survive_new_runtime(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            entries = (
                game("cloud", "library:gba:gc-id", strategy="REMOTE_READ",
                     metadata=(("playcount", "99"),)),
                game("usb-a", "usb-a:gba/game.gba", readonly=True,
                     metadata=(("playcount", "4"), ("lastplayed", "20200101T010000"))),
                game("local", "local:gba/game.gba"),
                game("native-local", "native-usb:a:port:variant", strategy="NATIVE_USB"),
            )
            for entry in entries:
                self.assertEqual(completed_game(home, entry, 0), 0)
            for name in ("run1", "run2"):
                run = home / name
                run.mkdir(mode=0o700)
                projection(entries, run, home)
                rows = {r.findtext("path"): r for r in XML.parse(run / "catalog/gba/gamelist.xml").getroot()}
                for entry, count in zip(entries, ("1", "5", "1", "1")):
                    row = rows["./" + key_for(entry) + ".game"]
                    self.assertEqual(row.findtext("playcount"), count)
                    self.assertRegex(row.findtext("lastplayed"), r"^\d{8}T\d{6}$")
            self.assertEqual(len(load(home)), 4)
            self.assertEqual(store(home).stat().st_mode & 0o777, 0o600)
            # Same title is not identity. When USB is disconnected, it is
            # omitted from the projection but its history remains intact.
            run = home / "run3"
            run.mkdir()
            projection(entries[:1], run, home)
            self.assertEqual(len(XML.parse(run/"catalog/gba/gamelist.xml").getroot()), 1)
            self.assertIn(key_for(entries[1]), load(home))

    def test_failed_or_cancelled_not_counted_and_repeated_play(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            entry = game("local", "local:gba/test.gba")
            for status in (1, 2, -15):
                self.assertEqual(completed_game(home, entry, status), status)
            self.assertFalse(store(home).exists())
            for day in (1, 2):
                record(home, key_for(entry), {}, now=datetime(2026, 12, day, 9))
            self.assertEqual(load(home)[key_for(entry)], {
                "playcount": "2", "lastplayed": "20261202T090000"})
            self.assertEqual(completed_game(home, entry, 2), 2)
            self.assertEqual(load(home)[key_for(entry)]["playcount"], "2")

    def test_bad_history_preserved_and_success_not_turned_into_failure(self):
        with TemporaryDirectory() as work:
            home = Path(work)
            entry = game("cloud", "library:gba:gc-id", strategy="REMOTE_READ")
            file = store(home)
            file.write_bytes(b"corrupt")
            file.chmod(0o600)
            self.assertEqual(completed_game(home, entry, 0), 0)
            self.assertEqual(file.read_bytes(), b"corrupt")
            run = home / "run"
            run.mkdir()
            projection([entry], run, home)
            self.assertEqual(XML.parse(run / "catalog/gba/gamelist.xml").findtext("game/name"), "Same title")

    def test_portable_gamelist_overlay_does_not_overwrite_usb_history(self):
        entry = game("usb-a", "usb-a:gba/game.gba", metadata=(("playcount", "1"),))
        before = XML.fromstring("<game><playcount>2</playcount></game>")
        edited = XML.fromstring("<game><playcount>3</playcount><favorite>true</favorite></game>")
        private = {"playcount": "2", "lastplayed": "20261229T100000"}
        self.assertEqual(changes(edited, before, entry, Path("/unused"), Path("/run"), None,
                                 history=private), {"favorite": "true"})
        with self.assertRaises(ValueError):
            changes(edited, before, entry, Path("/unused"), Path("/run"), None)
