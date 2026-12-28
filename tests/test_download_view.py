from dataclasses import replace
from pathlib import Path
import unittest

from download_storage import Volume
from download_view import destinations
from test_download_install import plan


class DestinationView(unittest.TestCase):
    def setUp(self):
        self.internal = Volume("internal", Path("/storage"), 1, "ext4", 100, 25, 75, False)
        self.usb = Volume("A", Path("/media/private"), 2, "ext4", 1000, 400, 500, False)
        self.options = dict(plan=plan(), transport_available=True, peak_bytes=100,
                            reserve_bytes=50, reserved_by_uuid={},
                            internal_required_bytes=20, internal_reserved_bytes=10)

    def test_multiple_volumes_and_private_paths_not_exported(self):
        view = destinations({"internal": self.internal, "usb": (
            replace(self.usb, uuid="B", readonly=True), self.usb,
            replace(self.usb, uuid="C", free=20))}, **self.options)
        self.assertEqual([r["id"] for r in view["usb"]], ["A", "B", "C"])
        self.assertEqual([r["status"] for r in view["usb"]],
                         ["PREFLIGHT_OK", "READ_ONLY", "INSUFFICIENT_SPACE"])
        self.assertTrue(view["usb"][0]["selectable"])
        self.assertEqual(view["internal"]["status"], "INTERNAL_DISABLED")
        self.assertFalse(view["internal"]["selectable"])
        self.assertNotIn("/media", str(view))
        self.assertNotIn("/storage", str(view))

    def test_no_transport_never_selectable(self):
        view = destinations({"internal": self.internal, "usb": (self.usb,)},
                            **dict(self.options, transport_available=False))
        self.assertEqual(view["usb"][0]["status"], "CLOUD_TRANSFER_UNAVAILABLE")
        self.assertFalse(view["usb"][0]["selectable"])

    def test_reservations_and_internal_capacity(self):
        snapshot = {"internal": self.internal, "usb": (self.usb,)}
        for changes, expected in (
            ({"reserved_by_uuid": {"A": 400}}, "INSUFFICIENT_SPACE"),
            ({"internal_reserved_bytes": 60}, "INSUFFICIENT_INTERNAL_SPACE"),
            ({"reserved_by_uuid": None}, "UNKNOWN_SIZE"),
            ({"plan": None}, "UNKNOWN_SIZE"),
        ):
            with self.subTest(changes=changes):
                view = destinations(snapshot, **dict(self.options, **changes))
                self.assertEqual(view["usb"][0]["status"], expected)
                self.assertFalse(view["usb"][0]["selectable"])

    def test_empty_and_ambiguous_destinations(self):
        for usb in ((), (self.usb, self.usb)):
            view = destinations({"internal": None, "usb": usb}, **self.options)
            self.assertTrue(view["empty_usb"])
            self.assertIsNone(view["internal"])
