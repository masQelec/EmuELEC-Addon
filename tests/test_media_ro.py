import unittest
from unittest.mock import patch
from media_ro import identity, receipt, image_path, TARGET
from gaming_v1 import ProtocolError

class EditorialPinTests(unittest.TestCase):
    def test_identity(self):
        with patch("media_ro.starttime", return_value=123):
            request = identity("a"*64, "12345678-1234-1234-1234-123456789abc")
        self.assertEqual(request["starttime"], 123)
        self.assertEqual(request["generation"], "a"*64)

    def test_receipt_confines_root_and_generation(self):
        request = {"generation": "a"*64, "session": "session"}
        response = {"result": "OK", "generation": "a"*64,
                    "pin_id": "opaque", "media_root": str(TARGET)}
        self.assertEqual(receipt(response, request), {"session": "session", "pin_id": "opaque"})
        for changes in ({"media_root": "/storage"}, {"generation": "b"*64},
                        {"pin_id": ""}, {"result": "STALE"}):
            with self.assertRaises(ProtocolError):
                receipt(dict(response, **changes), request)

    def test_image_path(self):
        self.assertEqual(image_path("a"*64), TARGET / ("image-"+"a"*64))
        with self.assertRaises(ValueError):
            image_path("../secret")

    def test_pin_lifecycle(self):
        from media_ro import MediaPin
        from unittest.mock import Mock
        gateway = Mock()
        gateway.media_ro.side_effect = [
            {"result": "OK", "generation": "a"*64, "pin_id": "opaque",
             "media_root": str(TARGET)}, {"result": "RELEASED"}]
        with patch("media_ro.bind_option", return_value="bind"):
            pin = MediaPin(gateway, "a"*64, "12345678-1234-1234-1234-123456789abc")
            self.assertEqual(pin.acquire(), "bind")
        pin.release()
        self.assertIsNone(pin.pin)
        self.assertEqual(gateway.media_ro.call_args.args, ("release",))
        self.assertEqual(gateway.media_ro.call_args.kwargs["pid"], pin.request["pid"])
