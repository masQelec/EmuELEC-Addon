"""Directed coverage of the Kodi entry and Gaming v1 release handoff."""

import base64
import importlib
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from supervisor import DATA_MOUNT, Journal, Supervisor, Systemd, launch_command


class KodiLaunch(unittest.TestCase):
    def setUp(self):
        self.addon = Mock()
        self.addon.getAddonInfo.side_effect = {
            "id": "script.masqelec.retro.prototype", "path": str(Path(__file__).resolve().parents[2])
        }.__getitem__
        self.addon.getSettingBool.return_value = True
        self.addon.getSettingString.side_effect = {
            "r13_local_root": "/storage/My Games",
            "r13_usb_uuids": "d1da-1234, d1da-1234",
            "r13_usb_rom_root": "Carpeta ROM",
        }.__getitem__
        self.addon.getLocalizedString.side_effect = lambda value: str(value) + " {0}"
        self.dialog = Mock()
        self.dialog.yesno.return_value = True
        self.plugin = Mock()
        self.xbmc = Mock()
        self.xbmc.executeJSONRPC.return_value = '{"result":[]}'
        modules = {"xbmc": self.xbmc, "xbmcaddon": Mock(Addon=lambda: self.addon),
                   "xbmcgui": Mock(Dialog=lambda: self.dialog), "xbmcplugin": self.plugin,
                   "xbmcvfs": Mock(translatePath=lambda path: path)}
        with patch.dict(sys.modules, modules):
            self.entry = importlib.import_module("r15.kodi_entry")
            self.addCleanup(sys.modules.pop, "r15.kodi_entry", None)

    def invoke(self, query):
        argv = ["plugin://script.masqelec.retro.prototype/", "1", query]
        with patch.object(sys, "argv", argv), patch.object(sys, "path", list(sys.path)), \
                patch.object(self.entry.subprocess, "run") as run:
            self.entry.main()
            return run

    def test_games_directory_and_settings(self):
        self.invoke("?content_type=game").assert_not_called()
        targets = [call.args[1] for call in self.plugin.addDirectoryItem.call_args_list]
        self.assertEqual([url.split("=")[-1] for url in targets], ["USB", "LOCAL", "settings"])
        self.invoke("?action=settings").assert_not_called()
        self.addon.openSettings.assert_called_once()

    def test_confirmation_passes_selected_profile_to_supervisor(self):
        run = self.invoke("?action=USB")
        self.dialog.yesno.assert_called_once()
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--gaming-source") + 1], "USB")
        payload = command[command.index("--source-preferences") + 1]
        self.assertEqual(json.loads(base64.urlsafe_b64decode(payload)), {
            "local_root": "/storage/My Games", "usb_uuids": ["d1da-1234"],
            "usb_rom_root": "Carpeta ROM",
        })

    def test_active_playback_decline_and_unknown_source(self):
        self.invoke("?action=CLOUD").assert_not_called()
        self.xbmc.executeJSONRPC.return_value = '{"result":[{"playerid":1}]}'
        self.invoke("?action=LOCAL").assert_not_called()
        self.dialog.yesno.assert_not_called()
        self.xbmc.executeJSONRPC.return_value = '{"result":[]}'
        self.dialog.yesno.return_value = False
        self.invoke("?action=LOCAL").assert_not_called()


    def test_dispatch_preserves_existing_identity_proofs_with_kodi_settings(self):
        from r15 import dispatch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = root / ".r15"
            settings.mkdir(mode=0o700)
            profile = settings / "sources.json"
            identities = [{"source": "local", "path": "demo.nes", "identity": "old-identity"}]
            profile.write_text(json.dumps({"local_root": "/storage/old", "identity_proofs": identities}))
            profile.chmod(0o600)
            credential = root / "source-preferences"
            override = {"local_root": "/storage/new", "usb_uuids": [], "usb_rom_root": "roms"}
            credential.write_text(json.dumps(override))
            credential.chmod(0o400)

            class StopAfterSources(Exception):
                pass

            with patch.object(dispatch, "SOURCE_PREFERENCES", credential), \
                    patch.object(dispatch, "state_directory", return_value=root), \
                    patch.object(dispatch, "sources", side_effect=StopAfterSources) as sources, \
                    patch.dict("os.environ", {"MASQELEC_DATA": str(root), "XDG_RUNTIME_DIR": str(root),
                                              "MASQELEC_R15_SOURCE": "LOCAL"}), \
                    patch.object(sys, "argv", ["dispatch.py", "prepare"]):
                with self.assertRaises(StopAfterSources):
                    dispatch.main()
                sources.assert_called_once_with({**override, "identity_proofs": identities},
                                                "LOCAL", protection=None)
            self.assertEqual(json.loads(profile.read_text())["local_root"], "/storage/old")


    def test_frontend_accepts_kodi_credential_without_legacy_profile(self):
        path = Path(__file__).resolve().parents[2] / "r15/frontend.sh"
        source = path.read_text().split('mode=$1\n', 1)[1].split('case "$state"', 1)[0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            credentials = root / "credentials"
            credentials.mkdir()
            result_path = credentials / "source-preferences"
            script = 'state="$1"; mode="$2"; MASQELEC_R15_SOURCE="$3"\n' + source.replace(
                "/run/credentials/masqelec-retro-frontend.service", '"$state/credentials"')
            run = lambda admitted: subprocess.run(
                ["sh", "-c", script, "--", str(root), "USB", admitted], capture_output=True)
            self.assertEqual(run("USB").returncode, 2)
            result_path.write_text("{}")
            self.assertEqual(run("USB").returncode, 0)
            self.assertEqual(run("LOCAL").returncode, 2)


    def test_normal_projection_hides_only_the_old_diagnostic_system(self):
        from xml.etree import ElementTree as ET
        from r15.dispatch import projection

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            configuration = root / ".emulationstation/es_systems.cfg"
            configuration.parent.mkdir()
            legacy = (
                "<systemList><system><name>nes</name><path>~/roms/nes</path>"
                "<command>retro-kodi-launch %ROM%</command></system>"
                "<system><name>r15-stale</name></system>"
                "<system><name>cloud-c13</name></system></systemList>"
            )
            configuration.write_text(legacy)
            projection([], root, root)
            result = ET.parse(root / "r15-es_systems.cfg")
            self.assertEqual([node.text for node in result.findall("./system/name")], ["cloud-c13"])
            self.assertEqual(configuration.read_text(), legacy)


class Recovery(unittest.TestCase):
    def test_launch_orders_the_private_data_mount_before_preflight(self):
        command = launch_command("/usr/bin/python3", "/storage/addon/runtime/supervisor.py")
        boundary = command.index("/usr/bin/python3")
        self.assertIn(f"--property=Requires={DATA_MOUNT}", command[:boundary])
        self.assertIn(f"--property=After={DATA_MOUNT}", command[:boundary])

    def test_external_recovery_releases_after_supervisor_exits(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as tmp:
                area = Path(tmp)
                journal = Journal(area / "state", lock_path=area / "lock", boot_id="lab-boot")
                cloud = Mock(session="lab-session")
                cloud.call.return_value = {"mode": "GAMING", "result": "CONFIRMED"}
                platform = Mock()
                platform.kodi_invocation.return_value = "first"
                platform.kodi_active.side_effect = [False, True]
                if fail:
                    platform.wait_frontend.side_effect = RuntimeError("controlled failure")
                supervisor = Supervisor(journal, platform, gaming=lambda *_: cloud)
                self.assertEqual(supervisor.run(defer_release=True), not fail)
                self.assertEqual(journal.state["phase"], "CLOUD_FINALIZING")
                cloud.release.assert_not_called()
                platform.kodi_invocation.return_value = "new"
                recovery = Supervisor(Journal(area / "state", lock_path=area / "lock", boot_id="lab-boot"),
                                      platform, gaming=lambda *_: cloud)
                self.assertTrue(recovery.recover())
                platform.stop_frontend.assert_called_once()
                platform.start_kodi.assert_called_once()
                cloud.release.assert_called_once_with(reconciled=False)
                self.assertIsNone(recovery.journal.state["cloud_session"])
                self.assertFalse(recovery.journal.state["restore_pending"])
                self.assertEqual(recovery.journal.state["phase"], "FAILED" if fail else "COMPLETED")

    def test_profile_is_passed_read_only_to_the_existing_runtime_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            platform = Systemd(Path(tmp))
            (Path(tmp) / "r15-engines.json").touch()
            platform.admitted_source = "USB"
            platform.source_preferences = {
                "local_root": "/storage/roms", "usb_uuids": ["test-uuid"], "usb_rom_root": "roms",
            }
            captured = {}

            def unit(*args):
                for arg in args:
                    if arg.startswith("--property=LoadCredential="):
                        name, path = arg.split("=", 2)[2].split(":", 1)
                        self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
                        captured[name] = json.loads(Path(path).read_text())

            with patch.object(platform, "call", side_effect=unit), patch("supervisor.LOCK_PATH", tmp), \
                    patch("r13.storage.usb_protection_snapshot", return_value={"fixture": True}):
                platform.start_frontend()
            self.assertEqual(captured, {"usb-system-disks": {"fixture": True},
                                        "source-preferences": platform.source_preferences})
