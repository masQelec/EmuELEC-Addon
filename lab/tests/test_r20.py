"""Directed coverage of the identity, migration and combined-catalogue boundary."""

from dataclasses import replace
import base64
import importlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from r13.storage import Mount, resolve_usb, validate_source_preferences
from r15.dispatch import catalog_entries, key_for, select
from r20.migration import ADDON_ID, LEGACY_ID, migrate_userdata


class Migration(unittest.TestCase):
    def test_import_copies_settings_and_metadata_once_and_keeps_r19_for_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            old = directory / LEGACY_ID
            (old / "metadata").mkdir(parents=True)
            (old / "settings.xml").write_text("settings")
            (old / "metadata" / "game.xml").write_text("favorite")
            self.assertTrue(migrate_userdata(directory))
            new = directory / ADDON_ID
            self.assertEqual((new / "metadata" / "game.xml").read_text(), "favorite")
            (new / "settings.xml").write_text("new settings")
            self.assertFalse(migrate_userdata(directory))
            self.assertEqual((old / "settings.xml").read_text(), "settings")
            self.assertEqual((new / "settings.xml").read_text(), "new settings")

    def test_conflict_and_symlink_leave_originals_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old, new = root / LEGACY_ID, root / ADDON_ID
            old.mkdir()
            new.mkdir()
            (new / "settings.xml").write_text("existing")
            with self.assertRaises(ValueError):
                migrate_userdata(root)
            self.assertEqual((new / "settings.xml").read_text(), "existing")
            (new / "settings.xml").unlink()
            (old / "escape").symlink_to("/etc")
            with self.assertRaises(ValueError):
                migrate_userdata(root)
            self.assertEqual(list(new.iterdir()), [])


class Storage(unittest.TestCase):
    def test_multiple_uuids_common_layout_legacy_keys_and_cloud_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root / "a", root / "b"
            (a / "emulators/roms/nes").mkdir(parents=True)
            (a / "emulators/ports").mkdir()
            (a / "emulators/bios").mkdir()
            (a / "emulators/ports_scripts").mkdir()
            (a / "emulators/roms/nes/demo.nes").touch()
            (a / "emulators/ports/demo.native").touch()
            (a / "emulators/ports_scripts/demo.sh").touch()
            (b / "legacy/nes").mkdir(parents=True)
            (b / "legacy/nes/demo.nes").touch()
            mounts = [Mount("/dev/a", a, "ext4", False), Mount("/dev/b", b, "ext4", True)]
            devices = [
                {"type": "part", "tran": "usb", "path": "/dev/a", "uuid": "uuid-a"},
                {"type": "part", "tran": "usb", "path": "/dev/b", "uuid": "uuid-b"},
            ]
            sources = resolve_usb(devices, mounts, enabled=True, folder="legacy", common_layout=True,
                                  selectors=({"uuid": "uuid-b"}, {"uuid": "uuid-a"}))
            self.assertEqual([item.identity for item in sources], ["usb-uuid-b", "usb-uuid-a"])
            self.assertEqual(sources[1].system_directory("ports"), a / "emulators/ports")
            cloud = SimpleNamespace(library="demo-cloud", directory=root / "never-mounted",
                                    systems={"nes": {"games": {"remote": {"title": "Remote"}}}})
            entries = catalog_entries(sources, {}, c13_view=cloud)
            self.assertEqual({entry.key for entry in entries}, {
                "usb-uuid-a:nes/demo.nes", "usb-uuid-a:ports/demo.native",
                "usb-uuid-b:nes/demo.nes", "demo-cloud:nes:remote"})
            remote = next(entry for entry in entries if entry.source == "cloud")
            self.assertFalse(remote.available)
            for entry in (remote, replace(remote, available=True)):
                with self.assertRaisesRegex(ValueError, "CLOUD_RESOURCE_UNVERIFIED"):
                    select((entry,), key_for(entry))

    def test_preferences_do_not_advertise_new_gaming_v1_fields(self):
        legacy = {"local_root": "/storage/roms", "usb_uuids": ["uuid-a"], "usb_rom_root": "roms"}
        self.assertEqual(validate_source_preferences(legacy), legacy)
        with self.assertRaises(ValueError):
            validate_source_preferences({**legacy, "source": "CLOUD"})


class EntryPoint(unittest.TestCase):
    def test_games_lists_only_start_and_settings_and_never_admits_cloud(self):
        addon = Mock()
        addon.getAddonInfo.side_effect = {"id": ADDON_ID, "path": "/addon"}.__getitem__
        addon.getLocalizedString.side_effect = str
        plugin = Mock()
        gui = Mock()
        modules = {"xbmc": Mock(), "xbmcaddon": Mock(Addon=lambda: addon), "xbmcgui": gui,
                   "xbmcplugin": plugin, "xbmcvfs": Mock(translatePath=lambda path: path)}
        with patch.dict(sys.modules, modules):
            entry = importlib.import_module("r20.kodi_entry")
            self.addCleanup(sys.modules.pop, "r20.kodi_entry", None)
        url = f"plugin://{ADDON_ID}/"
        with patch("r20.migration.migrate_userdata", return_value=False), \
                patch.object(sys, "path", list(sys.path)), patch.object(entry.subprocess, "run") as run:
            with patch.object(sys, "argv", [url, "1", "?content_type=game"]):
                entry.main()
            targets = [call.args[1] for call in plugin.addDirectoryItem.call_args_list]
            self.assertEqual(targets, [url + "?action=start", url + "?action=settings"])
            with patch.object(sys, "argv", [url, "1", "?action=CLOUD"]):
                entry.main()
            run.assert_not_called()
            addon.getSettingBool.return_value = True
            addon.getSettingString.side_effect = {
                "r13_local_root": "", "r13_usb_uuids": "uuid-a,uuid-b", "r13_usb_rom_root": "legacy",
            }.__getitem__
            modules["xbmc"].executeJSONRPC.return_value = '{"result":[]}'
            gui.Dialog.return_value.yesno.return_value = True
            with patch("r13.storage.observed_mounts", return_value=()), \
                    patch("r13.storage.observed_block_devices", return_value=[]), \
                    patch("r13.storage.resolve_usb", return_value=(object(),)), \
                    patch.object(sys, "argv", [url, "1", "?action=start"]):
                entry.main()
            command = run.call_args.args[0]
            self.assertEqual(command[command.index("--gaming-source") + 1], "USB")
            preferences = json.loads(base64.urlsafe_b64decode(command[-1]))
            self.assertEqual(preferences["usb_uuids"], ["uuid-a", "uuid-b"])
            self.assertTrue(preferences["common_layout"])


if __name__ == "__main__":
    unittest.main()
