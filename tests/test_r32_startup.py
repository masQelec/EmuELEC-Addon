"""No device required: test one decoded bulk view and runtime proof reuse."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from gaming_mixed import Mixed, canonical, VERSION
from gaming_ipc import Gateway, Lane
from native_runtime import reuse_bundle
from gaming_v1 import ProtocolError
from hashlib import sha256
from uuid import uuid4


class Startup(TestCase):
    def test_runtime_snapshot_reuse_and_invalidation(self):
        root = Path("/storage/.kodi/addons/test")
        tree = Mock(root=root)
        snapshot = {root: ("fixture",)}
        verified = (tree, snapshot)
        self.assertIs(reuse_bundle(root, verified), verified)
        tree.verify.assert_called_once_with(snapshot)
        tree.verify.side_effect = PermissionError("changed")
        with self.assertRaises(PermissionError):
            reuse_bundle(root, verified)
        with self.assertRaises(PermissionError):
            reuse_bundle(Path("/other"), verified)

    def test_decoded_view_preserves_digest_check_and_no_legacy_roundtrip(self):
        library = str(uuid4())
        body = {"library": library, "generation": "a"*64, "platforms": {}}
        reply = dict(body, result="OK", version=VERSION, storage="UNVERIFIED",
                     expires_at=100, digest=sha256(canonical(body)).hexdigest())
        decoded = Mock(return_value=reply)
        old = Mock(side_effect=AssertionError("re-encoded bulk"))
        client = Mixed(old, str(uuid4()), str(uuid4()), clock=lambda: 10, view_exchange=decoded)
        self.assertEqual(client.open().library, library)
        old.assert_not_called()
        reply["digest"] = "b"*64
        with self.assertRaises(ProtocolError):
            client.open()

    def test_gateway_bulk_views_use_existing_lane(self):
        gateway = Gateway.__new__(Gateway)
        gateway.bulk = Mock(spec=Lane)
        gateway.bulk.request.return_value = {"result": "OK"}
        self.assertEqual(gateway.navigation_view(), {"result": "OK"})
        gateway.bulk.request.assert_called_once_with("gaming-navigation/1", {"operation": "view"}, 30)
        gateway.bulk.request.reset_mock()
        self.assertEqual(gateway.mixed_view(canonical({"operation": "open"}), 20), {"result": "OK"})
        gateway.bulk.request.assert_called_once_with("gaming-mixed/1", {"operation": "open"}, 20)
        with self.assertRaises(ValueError):
            gateway.mixed_view(canonical({"operation": "release"}), 20)

    def test_frontend_labels_are_one_complete_record(self):
        from native_i18n import frontend_labels, video_labels, translator
        for language in ("es_ES", "en_US", "pt_BR"):
            fields = frontend_labels(language).split("|")
            self.assertEqual(len(fields), 12)
            self.assertEqual(fields[0], language)
            self.assertEqual(fields[1], translator(language)("Preparing game..."))
            self.assertEqual(fields[2], translator(language)("Returning to Kodi..."))
            self.assertEqual("|".join(fields[3:]), video_labels(language))
