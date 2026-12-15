"""Exercise the Settings-derived paths with a synthetic NG/NE device snapshot."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from r13 import storage
from r15 import dispatch


class SettingsStorageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.block, self.sys_devices, self.udev, self.links = (
            self.root / name for name in ("block", "sys-dev", "udev", "by-uuid"))
        for directory in (self.block, self.sys_devices, self.udev, self.links):
            directory.mkdir()
        self.boot = self.disk("sda", "8:0")
        self.partition(self.boot, "sda1", "8:1", "BOOT")
        self.partition(self.boot, "sda2", "8:2", "SYSTEM")
        self.system = [
            storage.Mount("/dev/sda1", Path("/flash"), "vfat", True, "8:1"),
            storage.Mount("none", Path("/flash"), "tmpfs", True, "0:42"),
            storage.Mount("/dev/sda2", Path("/storage"), "ext4", False, "8:2"),
        ]

    def test_supervisor_evidence_recovers_usb_without_exposing_flash(self):
        other = self.disk("sdb", "8:16")
        self.partition(other, "sdb1", "8:17", "GAMES")
        self.partition(self.boot, "sda3", "8:3", "BOOT_EXTRA")
        mounts = self.system[1:] + [self.mount("games", "8:17"), self.mount("boot extra", "8:3")]
        boot = storage.BOOT_ID.read_text().strip()
        evidence = {"boot_id": boot, "disks": [{"device": "8:0", "inode": self.boot.stat().st_ino}]}
        options = dict(mounts=mounts, block=self.block, sys_devices=self.sys_devices,
                       udev=self.udev, uuid_links=self.links)
        self.assertEqual(storage.observed_block_devices(**options), ())
        volume, = storage.observed_block_devices(**options, protection=evidence)
        self.assertEqual(volume["uuid"], "GAMES")
        for invalid in (
            evidence | {"boot_id": "previous boot"},
            evidence | {"disks": [{"device": "8:0", "inode": 0}]},
            evidence | {"disks": [{"device": "8:16", "inode": other.stat().st_ino}]},
        ):
            with self.subTest(snapshot=invalid), self.assertRaises(ValueError):
                storage.observed_block_devices(**options, protection=invalid)

    def disk(self, name, number, *, usb=True):
        bus = self.root / ("usb-controller" if usb else "internal-controller")
        bus.mkdir(exist_ok=True)
        if usb and not (bus / "subsystem").is_symlink():
            (bus / "subsystem").symlink_to(self.root / "usb")
        disk = bus / name
        disk.mkdir()
        (disk / "dev").write_text(number)
        (disk / "size").write_text("4096")
        (disk / "slaves").mkdir()
        (self.block / name).symlink_to(disk)
        (self.sys_devices / number).symlink_to(disk)
        return disk

    def partition(self, disk, name, number, uuid=None):
        volume = disk / name
        volume.mkdir()
        (volume / "partition").touch()
        (volume / "dev").write_text(number)
        (self.sys_devices / number).symlink_to(volume)
        if uuid is not None:
            (self.udev / ("b" + number)).write_text(f"E:ID_FS_TYPE=ext4\nE:ID_FS_UUID={uuid}\n")
        return volume

    def mount(self, path, number, *, device="alias", fs="ext4", readonly=True):
        root = self.root / path
        (root / "roms").mkdir(parents=True, exist_ok=True)
        return storage.Mount(device, root, fs, readonly, number)

    def discover(self, mounts):
        return storage.observed_block_devices(mounts=mounts, block=self.block,
                                              sys_devices=self.sys_devices, udev=self.udev,
                                              uuid_links=self.links)

    def test_multiple_volumes_reconnect_with_uuid_and_same_personal_identity(self):
        disk = self.disk("sdb", "8:16")
        self.partition(disk, "sdb1", "8:17", "GAMES")
        self.partition(disk, "sdb2", "8:18", "EXTRA")
        other = self.disk("sdc", "8:32")
        self.partition(other, "sdc1", "8:33")
        (self.links / "LINK").symlink_to("/dev/sdc1")
        mounts = self.system + [self.mount("games", "8:17"), self.mount("extra", "8:18"),
                                self.mount("other usb", "8:33")]
        with patch.object(storage.subprocess, "run") as run:
            found = dispatch.sources({}, "USB", mounts=mounts, devices=self.discover(mounts))
            self.assertEqual([x.identity for x in found], ["usb-GAMES", "usb-EXTRA", "usb-LINK"])
            self.assertTrue(found[0].readonly)
            self.assertEqual(self.discover(self.system), [])
            (self.block / "sdb").unlink()
            replacement = self.disk("sdd", "8:48")
            self.partition(replacement, "sdd1", "8:49", "GAMES")
            mounts = self.system + [self.mount("new mount", "8:49", readonly=False)]
            again, = dispatch.sources({"usb_uuids": ["GAMES"]}, "USB",
                                      mounts=mounts, devices=self.discover(mounts))
            self.assertEqual(again.identity, found[0].identity)
            self.assertEqual(again.roms, self.root / "new mount/roms")
            self.assertFalse(again.readonly)
            run.assert_not_called()

    def test_excludes_internal_system_multimedia_and_ambiguous_or_missing_uuid(self):
        self.partition(self.boot, "sda3", "8:3", "BOOT_EXTRA")
        internal = self.disk("sde", "8:64", usb=False)
        self.partition(internal, "sde1", "8:65", "INTERNAL")
        disk = self.disk("sdb", "8:16")
        for index, uuid in enumerate(("DUP", "DUP", None, "CLOUD"), 1):
            self.partition(disk, f"sdb{index}", f"8:{16+index}", uuid)
        mounts = self.system + [self.mount("boot extra", "8:3"), self.mount("internal", "8:65")]
        mounts.extend(self.mount(f"USB{index}", f"8:{16+index}", fs=fs)
                      for index, fs in enumerate(("ext4", "ext4", "ext4", "fuse.rclone"), 1))
        devices = self.discover(mounts)
        self.assertEqual([d["uuid"] for d in devices], ["DUP", "DUP", None])
        devices[-1]["partuuid"] = "PARTITION-ONLY"
        self.assertEqual(dispatch.sources({}, "USB", mounts=mounts, devices=devices), ())
        self.assertEqual(self.discover(mounts[1:]), ())

    def test_blkid_fallback_only_for_mounted_volume_uses_filesystem_uuid(self):
        disk = self.disk("sdb", "8:16")
        self.partition(disk, "sdb1", "8:17")
        mount = self.mount("usb", "8:17")
        original_stat = Path.stat

        def block_stat(path, *args, **kwargs):
            if path == Path("/dev/sdb1"):
                return SimpleNamespace(st_mode=0o60660)
            return original_stat(path, *args, **kwargs)

        with patch.object(Path, "stat", block_stat), patch.object(storage.subprocess, "run") as run:
            run.return_value.stdout = '/dev/sdb1: PARTUUID="PART" UUID="FS-UUID" TYPE="ext4"'
            volume, = self.discover(self.system + [mount])
            self.assertEqual(volume["uuid"], "FS-UUID")
            self.assertEqual(run.call_args.args[0], ["/usr/sbin/blkid", "-c", "/dev/null", "/dev/sdb1"])
            self.assertEqual(self.discover(self.system), [])
            self.assertEqual(run.call_count, 1)
