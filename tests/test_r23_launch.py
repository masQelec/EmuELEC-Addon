"""Protect the launch handoff while Kodi owns the display and PVR state."""

import hashlib
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from storage import Mount
from launch_gate import LaunchGate
from recovery_units import LAUNCH_FILES, UNITS, add_missing, secure_unit_directory, verify_launch_modes
from supervisor import Journal, Supervisor, cloud_absent, launch_command


class Startup(unittest.TestCase):
    def fixtures(self, root):
        gate = LaunchGate.create(root / "lock")
        journal = Journal(root / "journal", lock_path=root / "lock", boot_id="lab")
        platform = Mock()
        platform.pvr_pids = {"service.tvheadend43.service": "99"}
        platform.kodi_invocation.return_value = "kodi-origin"
        return gate, journal, platform

    def test_recording_refuses_cloud_confirmation_and_kodi_stop(self):
        with TemporaryDirectory() as work:
            gate, journal, platform = self.fixtures(Path(work))
            gate.answer("recording")
            self.assertFalse(gate.answer("ready"))
            cloud = Mock(session="fixture-session")
            cloud.call.return_value = {"mode": "DRAINING", "result": "READY"}
            self.assertFalse(Supervisor(journal, platform, gaming=lambda *_: cloud,
                                        source="USB", gate=gate).run())
            self.assertEqual(gate.stage(), {"phase": "BLOCKED", "reason": "recording"})
            cloud.prepare.assert_called_once_with("USB")
            cloud.cancel.assert_called_once()
            cloud.confirm.assert_not_called()
            platform.stop_kodi.assert_not_called()

    def test_cloud_timeout_is_diagnostic_and_cancelled_without_stopping_kodi(self):
        from gaming_v1 import GamingTimeout

        with TemporaryDirectory() as work:
            gate, journal, platform = self.fixtures(Path(work))
            cloud = Mock(session="fixture-session")
            cloud.prepare.side_effect = GamingTimeout("deadline", code="ADMISSION_TIMEOUT")
            cloud.call.return_value = {"mode": "DRAINING", "result": "DRAINING"}
            self.assertFalse(Supervisor(journal, platform, gaming=lambda *_: cloud,
                                        source="USB", gate=gate).run())
            self.assertEqual(gate.stage(), {"phase": "FAILED", "cloud_reason": "ADMISSION_TIMEOUT"})
            cloud.cancel.assert_called_once()
            cloud.confirm.assert_not_called()
            platform.stop_kodi.assert_not_called()
            self.assertIsNone(journal.state["cloud_session"])

    def test_local_usb_cancel_does_not_stop_kodi(self):
        with TemporaryDirectory() as work:
            gate, journal, platform = self.fixtures(Path(work))
            gate.answer("cancel")
            self.assertFalse(Supervisor(journal, platform, source="USB", gate=gate).run())
            self.assertEqual(gate.stage(), {"phase": "CANCELLED"})
            platform.stop_kodi.assert_not_called()

    def test_offline_is_only_available_without_cloud_installation_or_mount(self):
        with TemporaryDirectory() as work, patch("supervisor.CLOUD_ADDON", Path(work) / "cloud") as addon:
            self.assertTrue(cloud_absent(()))
            self.assertFalse(cloud_absent((Mount("cloud", Path("/storage/emulators/roms"), "fuse", True),)))
            addon.symlink_to(Path(work) / "missing")
            self.assertFalse(cloud_absent(()))
        command = launch_command("/usr/bin/python3", "/storage/addon/runtime/supervisor.py",
                                 ("--offline-usb", "--gaming-source", "USB"), interactive=True)
        self.assertIn("--offline-usb", command)
        self.assertNotIn("--confirm-pvr-cloud-idle", command)

    def test_existing_recovery_unit_is_preserved_instead_of_overwritten(self):
        with TemporaryDirectory() as work:
            destination = Path(work)
            content = {name: name.encode() for name in UNITS}
            existing = destination / UNITS[0]
            existing.write_bytes(b"installed unit")
            existing.chmod(0o644)
            with self.assertRaises(PermissionError):
                add_missing(destination, content)
            self.assertEqual(list(destination.iterdir()), [existing])
            self.assertEqual(existing.read_bytes(), b"installed unit")
            existing.write_bytes(content[UNITS[0]])
            self.assertTrue(add_missing(destination, content))
            self.assertFalse(add_missing(destination, content))
            self.assertEqual({file.name for file in destination.iterdir()}, set(UNITS))

    def test_kodi_zip_modes_are_restored_only_after_every_file_is_verified(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            runtime = root / "runtime"
            runtime.mkdir()
            runtime.chmod(0o755)
            rows = []
            for name in LAUNCH_FILES:
                path = runtime / name
                path.write_bytes(name.encode())
                path.chmod(0o644)
                rows.append(f"{hashlib.sha256(name.encode()).hexdigest()}  runtime/{name}\n")
            (root / "SHA256SUMS").write_text("".join(rows))
            (root / "SHA256SUMS").chmod(0o644)
            corrupt = runtime / LAUNCH_FILES[-1]
            corrupt.write_bytes(b"unexpected content")
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with self.assertRaises(PermissionError):
                    verify_launch_modes(fd)
                self.assertEqual({stat.S_IMODE(path.stat().st_mode) for path in runtime.iterdir()}, {0o644})
                corrupt.write_bytes(LAUNCH_FILES[-1].encode())
                verify_launch_modes(fd)
                verify_launch_modes(fd)
                self.assertEqual({stat.S_IMODE(path.stat().st_mode) for path in runtime.iterdir()}, {0o755})
            finally:
                os.close(fd)

    def test_only_the_expected_kodielec_directory_mode_is_hardened(self):
        with TemporaryDirectory() as work:
            path = Path(work)
            path.chmod(0o775)
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                secure_unit_directory(fd, os.geteuid(), os.getegid())
                secure_unit_directory(fd, os.geteuid(), os.getegid())
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755)
                path.chmod(0o777)
                with self.assertRaises(PermissionError):
                    secure_unit_directory(fd, os.geteuid(), os.getegid())
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o777)
            finally:
                os.close(fd)
