from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from download_storage import inventory
from storage import Mount


class DownloadStorage(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.devices = []
        self.mounts = []

    def add(self, uuid, *, readonly=False, fs="ext4"):
        i = len(self.devices) + 1
        root = self.root / str(i)
        root.mkdir()
        device = "/dev/sd" + chr(96 + i) + "1"
        number = "8:" + str(i)
        self.devices.append(dict(uuid=uuid, path=device, tran="usb",
                                 block_number=number))
        self.mounts.append(Mount(device, root, fs, readonly, number, i))
        return root

    def scan(self):
        return inventory(self.devices, self.mounts,
                         capacity_reader=lambda path: (1000, 400, 500))

    def test_empty_usb_and_multiple_devices(self):
        for uuid in ("C", "A", "B"):
            self.add(uuid)
        volumes = self.scan()
        self.assertEqual([v.uuid for v in volumes], ["A", "B", "C"])
        self.assertTrue(all(v.free == 500 and not v.readonly for v in volumes))
        self.assertTrue(all(not list(v.root.iterdir()) for v in volumes))

    def test_readonly_visible(self):
        self.add("A", readonly=True)
        self.assertTrue(self.scan()[0].readonly)

    def test_duplicate_uuid_rejected(self):
        self.add("A")
        self.add("A")
        self.assertEqual(self.scan(), ())

    def test_alias_rejected(self):
        self.add("A")
        m = self.mounts[0]
        self.mounts.append(Mount(m.device, self.root, m.fs, False,
                                 m.block_number, 2))
        self.assertEqual(self.scan(), ())

    def test_unsupported_filesystem_rejected(self):
        self.add("A", fs="fuse.rclone")
        self.assertEqual(self.scan(), ())

    def test_capacity_failure_rejected(self):
        self.add("A")
        def unavailable(path):
            raise OSError("disconnected")
        self.assertEqual(inventory(self.devices, self.mounts,
                                   capacity_reader=unavailable), ())

    def test_invalid_capacity_rejected(self):
        self.add("A")
        self.assertEqual(inventory(self.devices, self.mounts,
                                   capacity_reader=lambda p: (100, 90, 50)), ())
