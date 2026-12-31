"""Synthetic kernel topology + actual descriptor traversal; no mounted game assets."""
from dataclasses import replace
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import native_session as native
import path_trust as trust

class SquashFS(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "smg"
        self.root.mkdir()
        (self.root / "gamedata").mkdir()
        (self.root / "embedded").mkdir()
        (self.root / "gamedata/.prepared").write_text(next(iter(native.VARIANTS)))
        (self.root / "embedded/data").write_bytes(b"synthetic")
        for p in (self.root, *self.root.rglob("*")):
            p.chmod(0o777 if p.is_dir() else 0o666)
        device = lambda p: f"{os.major(p.stat().st_dev)}:{os.minor(p.stat().st_dev)}"
        self.parent = trust.Mount(1, 0, device(Path("/")), "/", Path("/"), "ext4", False, False)
        # Simulate mount IDs while retaining real openat/fstat/no-follow traversal.
        self.mount = trust.Mount(2, 1, device(self.root), "/", self.root,
                                 "squashfs", True, True, trust.CONTENT_FLAGS)
        # The fixture filesystem can share st_dev with its ancestors. Separate
        # only the synthetic parent topology's device check via a mount wrapper.
        self.mounts = [self.parent, self.mount]
        self.readonly = True
        real_check = trust.Topology.check
        real_node = trust.check_node
        def topology_check(obj, path, mount_id, dev, parent, **kw):
            return real_check(obj, path, mount_id, obj.by_id[mount_id].device, parent, **kw)
        def node(path, info, mount, **kw):
            if not path.is_relative_to(self.root):
                info = SimpleNamespace(st_mode=0o40755, st_uid=0)
            return real_node(path, info, mount, **kw)
        def descriptor(fd):
            p = Path(os.readlink(f"/proc/self/fd/{fd}"))
            return self.mount.mount_id if p.is_relative_to(self.root) else self.parent.mount_id
        self.parent = replace(self.parent, device="0:100")
        self.mount = replace(self.mount, device="7:23")
        self.mounts = [self.parent, self.mount]
        for target, effect in (( "read_mounts", lambda: self.mounts),
                               ("descriptor_mount", descriptor), ("check_node", node)):
            p = patch.object(trust, target, side_effect=effect)
            p.start(); self.addCleanup(p.stop)
        for obj, name, effect in ((trust.Topology, "check", topology_check),
                                  (native, "descriptor_mount", descriptor),
                                  (trust.os, "fstatvfs", lambda fd: SimpleNamespace(
                                      f_flag=os.ST_RDONLY if self.readonly else 0))):
            p = patch.object(obj, name, new=effect)
            p.start(); self.addCleanup(p.stop)

    def test_explicit_packaged_content_and_live_session(self):
        tree, snapshot, variant = native.content_tree(self.root, packaged=True)
        self.assertIn(self.root / "embedded/data", snapshot)
        self.assertEqual(variant, next(iter(native.VARIANTS.values())))
        platform = Mock()
        platform.kodi_state.return_value = "stopped"
        platform.unit_status.return_value = ("active", "")
        session = native.NativeSession((Mock(), {}), (tree, snapshot), variant)
        session.check_preparing(platform)
        self.mount = replace(self.mount, mount_id=3)
        self.mounts[1] = self.mount
        with self.assertRaises(PermissionError):
            session.check_preparing(platform)

    def test_game_stops_before_projection_cleanup_on_replacement(self):
        from contextlib import contextmanager
        tree, snapshot, variant = native.content_tree(self.root, packaged=True)
        session = native.NativeSession((Mock(), {}), (tree, snapshot), variant)
        platform = Mock()
        platform.kodi_state.return_value = "stopped"
        platform.unit_status.return_value = ("active", "")
        events = []
        @contextmanager
        def projection(*args, **kwargs):
            try:
                yield Path("/run/fixture"), []
            finally:
                events.append("projection_closed")
        def start(*args, **kwargs):
            self.mount = replace(self.mount, mount_id=3)
            self.mounts[1] = self.mount
            events.append("started")
        with patch.object(native, "projection", projection), \
             patch.object(native, "exited"), \
             patch.object(native, "stop_game", side_effect=lambda *a: events.append("stopped")), \
             patch.object(session, "start_native", side_effect=start):
            self.assertFalse(session.play(platform, native.GALAXY_ID, variant))
        self.assertEqual(events[:3], ["started", "stopped", "projection_closed"])

    def test_no_exception_for_executable_or_package(self):
        with self.assertRaises(PermissionError):
            trust.TrustedTree(self.root, ("embedded/data",)).verify()
        with self.assertRaises(PermissionError):
            native.content_tree(self.root, packaged=False)

    def test_mount_flags_parent_and_readonly(self):
        initial = self.mount
        for changes in ({"security_flags": trust.CONTENT_FLAGS - {flag}}
                        for flag in trust.CONTENT_FLAGS):
            self.mount = replace(initial, **changes)
            self.mounts[1] = self.mount
            with self.assertRaises(PermissionError):
                native.content_tree(self.root, packaged=True)
        for changes in ({"readonly": False}, {"super_readonly": False}, {"root": "/subdir"},
                        {"parent_id": 88}, {"fs": "ext4"}):
            self.mount = replace(initial, **changes)
            self.mounts[1] = self.mount
            with self.assertRaises(PermissionError):
                native.content_tree(self.root, packaged=True)
        self.mount = initial
        self.mounts[1] = initial
        self.readonly = False
        with self.assertRaises(PermissionError):
            native.content_tree(self.root, packaged=True)

    def test_nested_mount_and_alias_even_outside_required_data(self):
        tree, snapshot, _ = native.content_tree(self.root, packaged=True)
        for added in (replace(self.mount, mount_id=9, target=self.root / "__pycache__", device="7:24"),
                      replace(self.mount, mount_id=9, target=Path("/elsewhere"), root="/embedded"),
                      replace(self.mount, mount_id=9)):
            self.mounts.append(added)
            with self.assertRaises(PermissionError):
                tree.verify(snapshot)
            with self.assertRaises(PermissionError):
                tree.verify_content_root(snapshot)
            self.mounts.pop()

    def test_symlinks_special_files_and_unreadable_data(self):
        target = self.root / "extra"
        target.symlink_to(self.root / "embedded/data")
        with self.assertRaises(PermissionError):
            native.content_tree(self.root, packaged=True)
        target.unlink()
        (self.root / "__pycache__").mkdir()
        target = self.root / "__pycache__/bad"
        target.symlink_to("/etc/passwd")
        with self.assertRaises(PermissionError):
            native.content_tree(self.root, packaged=True)
        target.unlink()
        os.mkfifo(target)
        with self.assertRaises(PermissionError):
            native.content_tree(self.root, packaged=True)
        target.unlink()
        (self.root / "embedded/data").chmod(0o600)
        with self.assertRaises(PermissionError):
            native.content_tree(self.root, packaged=True)

    def test_live_check_is_metadata_only_and_rejects_replaced_root(self):
        tree, snapshot, _ = native.content_tree(self.root, packaged=True)
        with patch.object(trust.os, "listdir", side_effect=AssertionError("no recursive live scan")):
            tree.verify_content_root(snapshot)
        self.root.rename(self.root.with_name("old"))
        self.root.mkdir()
        with self.assertRaises(PermissionError):
            tree.verify_content_root(snapshot)

    def test_readonly_content_exception_does_not_change_ordinary_permissions(self):
        info = SimpleNamespace(st_mode=0o100666, st_uid=1000)
        with self.assertRaises(PermissionError):
            trust.check_node(self.root / "data", info, self.mount, directory=False, readonly=True)
        with self.assertRaises(PermissionError):
            trust.check_node(self.root / "data", SimpleNamespace(st_mode=0o104777, st_uid=1000),
                             self.mount, directory=False, immutable_content=True)


class LauncherPolicy(unittest.TestCase):
    def test_c_policy(self):
        import shutil
        import subprocess
        cc = shutil.which("cc")
        if not cc:
            self.skipTest("Host C compiler unavailable")
        source = r"""
#define _GNU_SOURCE
#include "native-squashfs-policy.h"
#include <assert.h>
int main(void) {
    unsigned long flags = ST_RDONLY | ST_NOSUID | ST_NODEV | ST_NOEXEC;
    assert(squashfs_data_policy(0x73717368UL, flags, S_IFDIR | 0777, true));
    assert(squashfs_data_policy(0x73717368UL, flags, S_IFREG | 0666, false));
    assert(!squashfs_data_policy(0xef53UL, flags, S_IFREG | 0666, false));
    assert(!squashfs_data_policy(0x73717368UL, flags & ~ST_RDONLY, S_IFREG | 0666, false));
    assert(!squashfs_data_policy(0x73717368UL, flags & ~ST_NOEXEC, S_IFREG | 0666, false));
    assert(!squashfs_data_policy(0x73717368UL, flags & ~ST_NOSUID, S_IFREG | 0666, false));
    assert(!squashfs_data_policy(0x73717368UL, flags & ~ST_NODEV, S_IFREG | 0666, false));
    assert(!squashfs_data_policy(0x73717368UL, flags, S_IFLNK | 0777, false));
    assert(!squashfs_data_policy(0x73717368UL, flags, S_IFREG | 04777, false));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "probe"
            headers = Path(__file__).resolve().parents[1] / "tools/src"
            subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-I", str(headers), "-x", "c", "-", "-o", str(exe)],
                           input=source, text=True, check=True)
            subprocess.run([str(exe)], check=True)

if __name__ == "__main__":
    unittest.main()
