"""Directed coverage of the Kodi entry and Gaming v1 release handoff."""

import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from supervisor import DATA_MOUNT, Journal, Supervisor, Systemd, launch_command


class RuntimeCompatibility(unittest.TestCase):
    def test_dispatch_preserves_existing_identity_proofs_with_kodi_settings(self):
        import dispatcher as dispatch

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
        path = Path(__file__).resolve().parents[1] / "addon/runtime/frontend.sh"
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


    def test_normal_projection_excludes_unadmitted_legacy_systems(self):
        from xml.etree import ElementTree as ET
        from dispatcher import projection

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
            result = ET.parse(root / "catalog-systems.cfg")
            self.assertEqual([node.text for node in result.findall("./system/name")], [])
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
            (Path(tmp) / "engines.json").touch()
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
                        if name == "storage-view":
                            captured[name] = Path(path).read_text().strip()
                        else:
                            captured[name] = json.loads(Path(path).read_text())

            from contextlib import nullcontext
            expected_view = "/run/masqelec-storage-view-a1_b2c3d/storage.xml"
            with patch.object(platform, "call", side_effect=unit), patch("supervisor.LOCK_PATH", tmp), \
                    patch("storage.usb_protection_snapshot", return_value={"fixture": True}), \
                    patch("download_status.storage_status", return_value=nullcontext(Path(expected_view))):
                platform.start_frontend()
            self.assertEqual(captured.pop("storage-view"), expected_view)
            self.assertEqual(captured, {"usb-system-disks": {"fixture": True},
                                        "source-preferences": platform.source_preferences})
