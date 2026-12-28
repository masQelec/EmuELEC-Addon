from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import unittest

from download_reservations import Reservations
from download_storage import Volume, destination_check


def volume(uuid="A", free=500, filesystem="ext4"):
    return Volume(uuid, Path("/media") / uuid, 1, filesystem, free, 0, free, False)


class ReservationTests(unittest.TestCase):
    def setUp(self):
        self.ledger = Reservations()
        self.internal = volume("internal", 100)
        self.volumes = (volume(), volume("B"))

    def observe(self):
        return {"usb": self.volumes, "internal": self.internal}

    def reserve(self, name, usb="A", **kwargs):
        options = dict(file_sizes=[200], peak_bytes=200, reserve_bytes=20,
                       internal_required_bytes=20)
        options.update(kwargs)
        return self.ledger.reserve(name, usb, observe=self.observe, **options)

    def test_reservations_are_serialized_and_released(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda i: self.reserve(str(i)), range(8)))
        self.assertEqual(results.count("RESERVED"), 2)
        self.assertEqual(results.count("INSUFFICIENT_SPACE"), 6)
        name = str(results.index("RESERVED"))
        self.assertTrue(self.ledger.release(name))
        self.assertFalse(self.ledger.release(name))
        self.assertEqual(self.reserve("later"), "RESERVED")

    def test_internal_shared_between_volumes(self):
        self.assertEqual(self.reserve("one", internal_required_bytes=80), "RESERVED")
        self.assertEqual(self.reserve("two", "B", internal_required_bytes=21),
                         "INSUFFICIENT_INTERNAL_SPACE")

    def test_duplicate_and_missing_volume(self):
        self.assertEqual(self.reserve("one"), "RESERVED")
        self.assertEqual(self.reserve("one", "B"), "TRANSFER_EXISTS")
        self.volumes = (volume("B"),)
        self.assertEqual(self.reserve("two"), "VOLUME_UNAVAILABLE")
        self.volumes = (volume(), volume())
        self.assertEqual(self.reserve("two"), "VOLUME_UNAVAILABLE")

    def test_bad_sizes(self):
        for sizes in (None, [], 42, [True], [-1], ["42"]):
            self.assertEqual(self.reserve("one", file_sizes=sizes), "UNKNOWN_SIZE")
        self.assertEqual(self.reserve("one", peak_bytes=199), "INVALID_PEAK_SIZE")

    def test_fat32_file_boundary(self):
        self.volumes = (volume(free=2**34, filesystem="vfat"),)
        size = 2**32
        self.assertEqual(self.reserve("one", file_sizes=[size], peak_bytes=size),
                         "FILE_TOO_LARGE")
        self.assertEqual(self.reserve("one", file_sizes=[size-1], peak_bytes=size-1),
                         "RESERVED")

    def test_readonly_and_internal_disabled(self):
        self.volumes = (replace(volume(), readonly=True),)
        self.assertEqual(self.reserve("one"), "READ_ONLY")
        self.assertEqual(destination_check(self.internal, file_sizes=[1], peak_bytes=1,
                                           reserve_bytes=0, reserved_bytes=0,
                                           internal=self.internal, internal_required_bytes=0),
                         "INTERNAL_DISABLED")

    def test_internal_unavailable(self):
        self.internal = None
        self.assertEqual(self.reserve("one"), "INSUFFICIENT_INTERNAL_SPACE")

    def test_revalidate_remaining_space_and_identity(self):
        self.assertEqual(self.reserve("one"), "RESERVED")
        def check(remaining=40):
            return self.ledger.revalidate("one", observe=self.observe,
                                          remaining_bytes=remaining, internal_remaining_bytes=10)
        self.volumes = (replace(volume(), free=65, used=435),)
        self.assertEqual(check(), "RESERVED")
        self.assertEqual(check(50), "INSUFFICIENT_SPACE")
        self.assertEqual(check(201), "INVALID_PEAK_SIZE")
        self.volumes = (replace(volume(), mount_id=2),)
        self.assertEqual(check(), "VOLUME_CHANGED")
        self.volumes = (replace(volume(), readonly=True),)
        self.assertEqual(check(), "READ_ONLY")
        self.volumes = ()
        self.assertEqual(check(), "VOLUME_UNAVAILABLE")
        self.ledger.release("one")
        self.assertEqual(check(), "TRANSFER_UNAVAILABLE")
