"""Private ARM64 launch discipline and build gates, without device access."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from dispatcher import graphics_launch
from native_runtime import PINNED
from vulkan_runtime import (NG, NG_CORE, NG_LOADER, NG_MALI, NG_SHARED, NG_EXTRA, ENGINE,
                            RECEIPT, ICD, MANIFEST, LIBRARIES, COMMIT, SCHEMA,
                            encoded, validate, private_dependency_check, private_library_path)
from ng_vulkan_link import link_command


class NGVulkan(unittest.TestCase):
    def test_cross_abi_switch_is_atomic_and_private(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "platform.txt").write_text(NG)
            original = ["ordinary", "--config", "config", "-L", "arm32-core"]
            environment = {"LD_LIBRARY_PATH": "/arm32", "MASQELEC_PAUSE_HOTKEYS": "controller:10;",
                           "VK_DRIVER_FILES": "/foreign", "KBASE_LEGACY_STICKY": "0"}
            with patch("vulkan_runtime.validate", return_value=True),                  patch("vulkan_runtime.physical_display", return_value=True),                  patch("dispatcher.artifacts", return_value=root / NG_MALI):
                command, child, mode = graphics_launch(original, environment, "vulkan", "snes9x",
                                          ("snes", "token"), root, {}, root / "mask")
                self.assertEqual(mode, "vulkan")
                self.assertEqual(command[:5], [str(root / NG_LOADER), "--inhibit-cache",
                                 "--library-path", private_library_path(root), str(root / ENGINE)])
                self.assertEqual(command[command.index("-L") + 1], str(root / NG_CORE))
                self.assertEqual(child["LD_LIBRARY_PATH"], private_library_path(root))
                self.assertNotIn(str(root / "lib"), child["LD_LIBRARY_PATH"].split(":"))
                self.assertEqual(child["KODIELEC_FBDEV_MALI_LIBRARY"], str(root / NG_MALI))
                self.assertEqual(original[-1], "arm32-core")
                self.assertEqual(graphics_launch(original, environment, "auto", "snes9x",
                                          ("snes", "token"), root, {}, root / "mask")[0], original)
                with self.assertRaisesRegex(ValueError, "Invalid private"):
                    graphics_launch(["ordinary"], environment, "vulkan", "snes9x",
                                    ("snes", "token"), root, {}, root / "mask")

    def test_private_receipt_requires_core_loader_and_shared_libraries(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            files = {ICD: encoded(MANIFEST), ENGINE: b"engine", NG_CORE: b"core",
                     **{name: b"mock" for name in LIBRARIES | dict.fromkeys(NG_SHARED)},
                     NG_EXTRA + "libxkbcommon.so.0": b"extra"}
            records = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
            records.update(LIBRARIES)
            records.update(PINNED)
            files[RECEIPT] = encoded({"schema": SCHEMA, "platform": NG, "abi": "aarch64",
                    "mode": "private-ng-khr-display", "commit": COMMIT,
                    "files": {name: records[name] for name in files if name not in NG_SHARED},
                    "shared": {name: records[name] for name in NG_SHARED}})
            records[RECEIPT] = hashlib.sha256(files[RECEIPT]).hexdigest()
            for name, data in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                path.chmod(0o755)
            artifact = lambda root, records, name, abi=None: root / name
            self.assertTrue(validate(root, records, NG, artifact))
            with self.assertRaisesRegex(ValueError, "Cross-ABI"):
                validate(root, {n: d for n, d in records.items() if n != NG_CORE}, NG, artifact)
            with self.assertRaisesRegex(ValueError, "Incomplete shared"):
                validate(root, {n: d for n, d in records.items() if n != NG_MALI}, NG, artifact)
            (root / NG_LOADER).chmod(0o644)
            self.assertFalse(validate(root, records, NG, artifact))

    def test_loader_refuses_system_resolution(self):
        root = Path("/addon")
        output = "linux-vdso.so.1 (0x123)\nlibc.so.6 => /addon/native-runtime/lib/libc.so.6 (0x456)\n"
        with patch("vulkan_runtime.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=output)) as run:
            private_dependency_check(root, {}, {})
            self.assertEqual(run.call_count, 2)
        with patch("vulkan_runtime.subprocess.run", return_value=SimpleNamespace(returncode=0,
                  stdout="libc.so.6 => /usr/lib/libc.so.6 (0x123)\n")):
            with self.assertRaisesRegex(ValueError, "ajena"):
                private_dependency_check(root, {}, {})

    def test_private_relink_uses_real_crt(self):
        cmd = link_command("cc obj.o -o retroarch -lm -lc -pie -lSDL2", "cc", "c++",
                           Path("/glibc/usr/lib64"), Path("/runtime"), Path("/out"),
                           lambda driver, name: "/gcc/" + name)
        self.assertIn("/glibc/usr/lib64/crt1.o", cmd)
        self.assertIn("/runtime/ld-linux-aarch64.so.1", cmd)
        self.assertIn("/runtime/libc.so.6", cmd)
        self.assertNotIn("-lc", cmd)
        self.assertIn("-lSDL2", cmd)
        with self.assertRaises(ValueError):
            link_command("", "cc", "c++", Path("/crt"), Path("/lib"), Path("/out"), lambda *a: "")

    def test_build_rejects_ne_kernel_baseline_and_foreign_abi(self):
        from ng_vulkan_overlay import arm64
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "binary"
            header = bytearray(64)
            header[:7] = b"\x7fELF\x02\x01\x01"
            header[16:18] = (2).to_bytes(2, "little")
            header[18:20] = (183).to_bytes(2, "little")
            path.write_bytes(header)
            with patch("ng_vulkan_overlay.subprocess.check_output", return_value="OS: Linux, ABI: 5.4.0"):
                with self.assertRaisesRegex(ValueError, "Linux 4.9"):
                    arm64(path, executable=True)
            with patch("ng_vulkan_overlay.subprocess.check_output", return_value="OS: Linux, ABI: 4.9.0\nRequesting program interpreter: /lib/ld-linux-aarch64.so.1\nName: GLIBC_2.40"):
                with self.assertRaisesRegex(ValueError, "newer glibc"):
                    arm64(path, executable=True)
            header[4] = 1
            path.write_bytes(header)
            with self.assertRaisesRegex(ValueError, "not AArch64"):
                arm64(path, executable=True)
