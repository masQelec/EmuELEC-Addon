"""Directed trust tests reusing the sanitized R18 kernel mount capture."""
from dataclasses import replace
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import gaming_v1, path_trust as trust
from supervisor import verify_trusted_install

PHYSICAL = Path(__file__).resolve().parent / "fixtures"
ROOT = Path("/")
STORAGE = Path("/storage")


def captured_mounts():
    mounts = json.loads((PHYSICAL / "ng-mounts.json").read_text())
    return [
        trust.Mount(row["id"], row["parent"], row["device"], row["root"],
                    Path(row["target"]), row["fstype"], "ro" in row["options"].split(","),
                    "ro" in row["super_options"].split(","))
        for row in mounts
    ]


def inode(mode, uid=0):
    return SimpleNamespace(st_mode=mode, st_uid=uid)


class CapturedTopologyTests(unittest.TestCase):
    def setUp(self):
        self.mounts = captured_mounts()
        self.root, = (m for m in self.mounts if m.target == ROOT)
        self.storage, = (m for m in self.mounts if m.target == STORAGE)
        self.topology = trust.Topology(self.mounts)

    def test_real_ng_immutable_root_and_storage_transition(self):
        gate, = (line for line in (PHYSICAL / "ng-root.txt").read_text().splitlines()
                 if line.startswith("/ mode="))
        self.assertIn("fs_readonly=True", gate)
        mode = int(gate.split()[1].partition("=")[2], 8)
        root = self.topology.check(ROOT, self.root.mount_id, self.root.device, None)
        trust.check_node(ROOT, inode(stat.S_IFDIR | mode), root, directory=True, readonly=True)
        self.assertEqual(self.topology.check(STORAGE, self.storage.mount_id, self.storage.device, root),
                         self.storage)

    def test_permission_exception_requires_kernel_and_both_mount_readonly_flags(self):
        for mount, flag in ((self.root, False), (replace(self.root, fs="ext4"), True),
                            (replace(self.root, readonly=False), True),
                            (replace(self.root, super_readonly=False), True)):
            with self.subTest(mount=mount, readonly=flag), self.assertRaises(PermissionError):
                trust.check_node(ROOT, inode(stat.S_IFDIR | 0o775), mount, directory=True, readonly=flag)
        for path, mode, uid in ((ROOT, 0o4755, 0), (ROOT, 0o775, 1000), (STORAGE, 0o775, 0)):
            with self.subTest(path=path, mode=mode, uid=uid), self.assertRaises(PermissionError):
                trust.check_node(path, inode(stat.S_IFDIR | mode, uid), self.root,
                                 directory=True, readonly=True)

    def test_stacked_overlay_bind_and_wrong_kernel_identity_rejected(self):
        for added in (replace(self.root, mount_id=500, fs="overlay"),
                      replace(self.root, mount_id=500, target=Path("/another-root")),
                      replace(self.storage, mount_id=500, target=Path("/another-storage"))):
            with self.subTest(mount=added), self.assertRaises(PermissionError):
                topology = trust.Topology(self.mounts + [added])
                root = topology.check(ROOT, self.root.mount_id, self.root.device, None)
                topology.check(STORAGE, self.storage.mount_id, self.storage.device, root)
        addon = STORAGE / "addon"
        bound = replace(self.storage, mount_id=501, parent_id=self.storage.mount_id,
                        target=addon, root="/elsewhere")
        overlay = replace(bound, fs="overlay", root="/", device="0:58")
        for mount in (bound, overlay):
            with self.subTest(mount=mount), self.assertRaises(PermissionError):
                trust.Topology(self.mounts + [mount]).check(
                    addon, mount.mount_id, mount.device, self.storage, package=True)
        with self.assertRaises(PermissionError):
            self.topology.check(ROOT, self.root.mount_id, "0:1", None)
        with self.assertRaises(PermissionError):
            self.topology.check(STORAGE, 99999, self.storage.device, self.root)


class EntrypointTrustTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.controller = self.root / "service.cloud.masqelec"
        self.lib = self.controller / "lib"
        self.lib.mkdir(parents=True)
        (self.controller / "addon.xml").write_text('<addon id="service.cloud.masqelec"/>')
        self.game = self.lib / "gaming.py"
        self.game.write_text("import sys\nprint(sys.stdin.read())\n")
        self.emuelec = self.root / "emuelec"
        for name in ("runtime/supervisor.py", "runtime/seccomp-launch", "runtime/frontend.sh",
                     "runtime/retro-kodi-launch", "runtime/storage-setup.py", "runtime/profile_storage.py", "lib/libseccomp.so.2",
                     "bin/emulationstation", "bin/retroarch", "runtime/path_trust.py"):
            target = self.emuelec / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch()
        for path in self.root.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)
        observed = trust.check_node

        def root_owned_fixture(path, info, mount, **options):
            # Run the descriptor walks on real files as an unprivileged lab user.
            # Synthetic fixture entries represent root ownership. Keep actual type and mode.
            if path == self.root or path.is_relative_to(self.root):
                info = inode(info.st_mode)
            elif path in self.root.parents and path != ROOT:
                info = inode(stat.S_IFDIR | 0o755)
            return observed(path, info, mount, **options)

        patcher = patch.object(trust, "check_node", root_owned_fixture)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_both_entrypoints_reject_writable_or_symlink_descendants(self):
        for verify, code in ((lambda: gaming_v1.installed_command(self.controller), self.game),
                             (lambda: verify_trusted_install(self.emuelec), self.emuelec / "bin/retroarch")):
            verify()
            code.chmod(0o666)
            with self.assertRaises(PermissionError):
                verify()
            code.unlink()
            code.symlink_to("/usr/bin/python3")
            with self.assertRaises(PermissionError):
                verify()

    def test_shared_prefix_and_required_scan_are_checked_once(self):
        extra = self.lib / "extra.py"
        extra.write_text("pass")
        extra.chmod(0o644)
        tree = trust.TrustedTree(self.controller, ("addon.xml", "lib/gaming.py", "lib/extra.py"),
                                 scan=("lib",))
        seen = []
        check = trust.check_node

        def observe(path, *args, **kwargs):
            seen.append(path)
            return check(path, *args, **kwargs)

        with patch.object(trust, "check_node", observe):
            snapshot = tree.verify()
        for path in (self.controller, self.lib, self.game, extra):
            self.assertIn(path, snapshot)
            self.assertEqual(seen.count(path), 1)
        extra.unlink()
        with self.assertRaises(FileNotFoundError):
            tree.verify()
        extra.mkdir()
        with self.assertRaises(PermissionError):
            tree.verify()

    def test_controller_identity_and_pinned_execution(self):
        call = gaming_v1.installed_command(self.controller)
        self.assertEqual(call(b"frame", 3), b"frame\n")
        (self.controller / "addon.xml").write_text('<addon id="other"/>')
        with self.assertRaisesRegex(PermissionError, "changed"):
            call(b"frame", 3)
        with self.assertRaisesRegex(PermissionError, "identity"):
            gaming_v1.installed_command(self.controller)

    def test_frozen_cloud_controller_accepts_the_deployed_invocation(self):
        package = os.environ.get("R18_CLOUD_ZIP")
        if not package:
            self.skipTest("Provide the frozen Cloud 2.3.36.3 ZIP via R18_CLOUD_ZIP")
        with ZipFile(package) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                relative = Path(entry.filename)
                self.assertEqual(relative.parts[0], self.controller.name)
                self.assertNotIn("..", relative.parts)
                target = self.root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(entry))
        for item in self.controller.rglob("*"):
            item.chmod(0o755 if item.is_dir() else 0o644)
        call = gaming_v1.installed_command(self.controller)
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        request = json.dumps({"version": 1, "operation": "capabilities", "boot_id": boot}).encode()
        if os.geteuid() == 0:
            self.assertEqual(set(json.loads(call(request, 3))["sources"]), {"LOCAL", "USB"})
        else:
            with self.assertRaises(subprocess.CalledProcessError) as error:
                call(request, 3)
            self.assertEqual(json.loads(error.exception.stdout)["reason"], "UNAUTHORIZED")

    def test_path_replaced_while_running_cannot_return_trusted_response(self):
        call = gaming_v1.installed_command(self.controller)

        def replace_path(*args, **kwargs):
            pinned = kwargs["pass_fds"][0]
            self.assertEqual(os.readlink(f"/proc/self/fd/{pinned}"), str(self.controller))
            self.controller.rename(self.root / "old-controller")
            self.controller.symlink_to(self.root / "old-controller")
            return SimpleNamespace(stdout=b"fake response")

        with patch.object(gaming_v1.subprocess, "run", replace_path), self.assertRaises(OSError):
            call(b"frame", 3)

    def test_mount_change_during_exchange_invalidates_response(self):
        call = gaming_v1.installed_command(self.controller)
        mounts = trust.read_mounts()
        covering = next(m for m in mounts if m.target == ROOT)
        overlay = replace(covering, mount_id=max(m.mount_id for m in mounts) + 1,
                          parent_id=covering.mount_id, fs="overlay", target=self.lib)
        with patch.object(trust, "read_mounts", side_effect=[mounts, mounts + [overlay]]):
            with patch.object(gaming_v1.subprocess, "run", return_value=SimpleNamespace(stdout=b"reply")):
                with self.assertRaises(PermissionError):
                    call(b"frame", 3)
