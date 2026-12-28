"""Directed coverage of the identity, migration and combined-catalogue boundary."""

from dataclasses import replace
import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from storage import Mount, resolve_usb, validate_source_preferences
from dispatcher import catalog_entries, key_for, select
from userdata_migration import ADDON_ID, LEGACY_ID, migrate_userdata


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
    def test_games_launches_without_intermediate_menu_or_confirmation(self):
        addon = Mock()
        addon.getAddonInfo.side_effect = {"id": ADDON_ID, "path": "/addon"}.__getitem__
        addon.getLocalizedString.side_effect = str
        addon.getSettingString.return_value = "personalizada"
        plugin = Mock()
        gui = Mock()
        gui.WindowDialog = type("WindowDialog", (), {})
        modules = {"xbmc": Mock(), "xbmcaddon": Mock(Addon=lambda: addon), "xbmcgui": gui,
                   "xbmcplugin": plugin, "xbmcvfs": Mock(translatePath=lambda path: path)}
        with patch.dict(sys.modules, modules):
            entry = importlib.import_module("default")
            self.addCleanup(sys.modules.pop, "default", None)
        url = f"plugin://{ADDON_ID}/"
        order = []
        plugin.endOfDirectory.side_effect = lambda *args, **kwargs: order.append("kodi")
        loading = Mock()
        loading.show.side_effect = lambda: order.append("emuelec")
        with patch.object(entry, "Loading", return_value=loading), \
                patch("userdata_migration.migrate_userdata", return_value=False), \
                patch("launch_gate.LaunchGate.create", return_value=object()), \
                patch.object(sys, "path", list(sys.path)), patch.object(entry, "start", return_value=None) as start:
            with patch.object(entry, "media_decision", return_value="ready"):
                with patch.object(sys, "argv", [url, "1", "?content_type=game"]):
                    entry.main()
                self.assertEqual(order, ["emuelec", "kodi"])
                self.assertEqual(start.call_args.args[2], {
                    "local_root": "/storage/roms", "usb_uuids": [],
                    "usb_rom_root": "personalizada", "common_layout": True,
                })
                with patch.object(sys, "argv", [url, "1", "?action=CLOUD"]):
                    entry.main()
            start.assert_called_once()
            plugin.addDirectoryItem.assert_not_called()
            gui.Dialog.return_value.yesno.assert_not_called()

    def test_background_respects_cancellation_and_only_dismisses_toast_on_handoff(self):
        gui, kodi = Mock(), Mock()
        class Window:
            def __init__(self):
                self.show = Mock()
                self.close = Mock()
                self.addControls = Mock()
            def getWidth(self):
                return 1280
            def getHeight(self):
                return 720
        gui.WindowDialog = Window
        modules = {name: Mock() for name in ("xbmcaddon", "xbmcplugin", "xbmcvfs")}
        with patch.dict(sys.modules, {**modules, "xbmcgui": gui, "xbmc": kodi}):
            entry = importlib.import_module("default")
            self.addCleanup(sys.modules.pop, "default", None)
            loading = entry.Loading(str, Path("/addon"))
        loading.show()
        self.assertFalse(loading.cancelled)
        loading.window.onAction(Mock(getId=Mock(return_value=92)))
        self.assertTrue(loading.cancelled)
        loading.window.close.assert_not_called()
        for phase in ("DISCOVERING_USB", "CHECKING_LIBRARIES", "CLOUD_PREPARE", "MEDIA_GATE"):
            loading.phase(phase)
        kodi.executebuiltin.assert_not_called()
        loading.commit()
        self.assertFalse(loading.cancelled)
        loading.window.onAction(Mock(getId=Mock(return_value=10)))
        self.assertFalse(loading.cancelled)
        loading.phase("STOPPING_KODI")
        loading.dismiss_shutdown_notification()
        kodi.executebuiltin.assert_called_once_with("Dialog.Close(10107,true)")
        loading.close()
        loading.window.close.assert_called_once()
        self.assertEqual([call.args[0] for call in gui.ControlLabel.return_value.setLabel.call_args_list],
                         ["31025", "31026", "31027", "31052", "31028"])
        gui.DialogProgress.assert_not_called()

    def test_kodi_blocks_recording_and_uncertain_active_pvr(self):
        gui = Mock()
        gui.WindowDialog = type("WindowDialog", (), {})
        modules = {name: Mock() for name in ("xbmc", "xbmcaddon", "xbmcplugin", "xbmcvfs")}
        with patch.dict(sys.modules, {**modules, "xbmcgui": gui}):
            entry = importlib.import_module("default")
            self.addCleanup(sys.modules.pop, "default", None)
        for response, managed, decision in (
            ({"available": True, "recording": True, "scanning": False}, True, "recording"),
            ({"available": False, "recording": False, "scanning": False}, True, "pvr-unknown"),
            ({"available": True, "recording": False, "scanning": False}, True, "ready"),
            (None, False, "ready"),
        ):
            with self.subTest(response=response), patch.object(entry, "rpc", side_effect=[[], response]):
                self.assertEqual(entry.media_decision(managed), decision)


if __name__ == "__main__":
    unittest.main()
