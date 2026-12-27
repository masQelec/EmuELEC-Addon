"""Regression for Kodi ZIP extraction stripping executable modes."""
from contextlib import redirect_stderr
import hashlib
import io
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from recovery_units import REQUIRED_LAUNCH_PATHS, OPTIONAL_LAUNCH_PATHS, verify_launch_modes
from supervisor import Systemd


class InstallModes(unittest.TestCase):
    def fixture(self, root, paths):
        rows = []
        for name in paths:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            for parent in path.parents:
                if parent == root:
                    break
                parent.chmod(0o755)
            data = name.encode()
            path.write_bytes(data)
            path.chmod(0o644)
            rows.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
        (root / "SHA256SUMS").write_text("".join(rows))
        (root / "SHA256SUMS").chmod(0o644)

    def mode(self, root, name):
        return stat.S_IMODE((root / name).stat().st_mode)

    def test_ng_and_ne_only_fixed_executables(self):
        for optional in (("vulkan-runtime/retroarch-vulkan",),
                         OPTIONAL_LAUNCH_PATHS):
            with self.subTest(optional=optional), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                paths = REQUIRED_LAUNCH_PATHS + optional
                data = "runtime/untrusted.sh"
                self.fixture(root, (*paths, data))
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    verify_launch_modes(fd, paths)
                    verify_launch_modes(fd, paths)
                    self.assertTrue(all(self.mode(root, name) == 0o755 for name in paths))
                    self.assertEqual(self.mode(root, data), 0o644)
                    with self.assertRaises(ValueError):
                        verify_launch_modes(fd, (*paths, data))
                finally:
                    os.close(fd)

    def test_canary_integrity_and_links_fail_before_any_chmod(self):
        paths = REQUIRED_LAUNCH_PATHS + ("runtime/seccomp-arm64-canary",)
        for fault in ("digest", "hardlink", "symlink", "writeable"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                self.fixture(root, paths)
                canary = root / paths[-1]
                if fault == "digest":
                    canary.write_bytes(b"tampered")
                elif fault == "hardlink":
                    os.link(canary, root / "hardlink")
                elif fault == "symlink":
                    canary.rename(root / "target")
                    canary.symlink_to(root / "target")
                else:
                    canary.chmod(0o666)
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    with self.assertRaises(OSError):
                        verify_launch_modes(fd, paths)
                    self.assertTrue(all(self.mode(root, name) == 0o644 for name in paths[:-1]))
                finally:
                    os.close(fd)

    def test_isolation_failure_keeps_stderr_and_original_exit_status(self):
        system = Systemd(Path("/package"))
        error = subprocess.CalledProcessError(
            125, ["systemd-run"], output="ignored",
            stderr="seccomp-launch: carga rechazada (-14)")
        diagnostic = io.StringIO()
        with patch("supervisor.verify_trusted_install"), \
                patch.object(system, "runtime_options", return_value=()), \
                patch.object(system, "call", side_effect=error), redirect_stderr(diagnostic):
            with self.assertRaises(subprocess.CalledProcessError) as caught:
                system.probe_isolation()
        self.assertIs(caught.exception, error)
        self.assertIn("carga rechazada (-14)", diagnostic.getvalue())


if __name__ == "__main__":
    unittest.main()
