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


class StartupOverlap(TestCase):
    def test_kodi_stop_and_preparation_overlap_and_join(self):
        from threading import Event
        from supervisor import Systemd, KODI
        platform = Systemd(Path("/tmp"))
        stopping, prepared, finished = Event(), Event(), Event()
        platform.kodi_state = Mock(side_effect=["active", "stopped"])
        platform.local_native_needed = Mock(return_value=True)
        def stop(*args, **kwargs):
            self.assertEqual(args, ("systemctl", "stop", KODI))
            self.assertEqual(kwargs, {"timeout": 40})
            stopping.set()
            self.assertTrue(prepared.wait(2))
            finished.set()
        def local():
            self.assertTrue(stopping.wait(2))
            self.assertFalse(finished.is_set())
        platform.call = Mock(side_effect=stop)
        platform.prepare_local_native = Mock(side_effect=local)
        platform.prepare_editorial_pin = Mock(side_effect=prepared.set)
        platform.stop_kodi()
        self.assertTrue(finished.is_set())
        self.assertEqual(platform.kodi_state.call_count, 2)
        platform.call.assert_called_once()

    def test_stop_failure_propagates_after_startup_work(self):
        from supervisor import Systemd
        from subprocess import CalledProcessError
        platform = Systemd(Path("/tmp"))
        platform.kodi_state = Mock(return_value="active")
        platform.local_native_needed = Mock(return_value=True)
        platform.prepare_local_native = Mock()
        platform.prepare_editorial_pin = Mock()
        platform.call = Mock(side_effect=CalledProcessError(1, "systemctl"))
        with self.assertRaises(CalledProcessError):
            platform.stop_kodi()
        platform.prepare_editorial_pin.assert_called_once()
        platform.kodi_state.assert_called_once()

    def test_local_discovery_reused_and_usb_candidate_not_replaced(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from supervisor import Systemd
        with TemporaryDirectory() as work:
            root = Path(work)
            (root / "native-runtime").mkdir()
            (root / "native-runtime/receipt.json").touch()
            platform = Systemd(root)
            platform.admitted_source = "USB"
            native = Mock(usb_source=None)
            with patch("native_session.NativeSession.discover", return_value=native) as discover:
                platform.prepare_local_native()
                platform.prepare_local_native()
                self.assertIs(platform.native_session, native)
                discover.assert_called_once_with(root)
            platform = Systemd(root)
            platform.admitted_source = "USB"
            usb = Mock()
            platform.native_session = usb
            with patch("native_session.NativeSession.discover") as discover:
                platform.prepare_local_native()
                discover.assert_not_called()
            self.assertIs(platform.native_session, usb)

    def test_editorial_attempt_once_and_successful_receipt_reused(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from supervisor import Systemd
        platform = Systemd(Path("/tmp"))
        platform.navigation_view = SimpleNamespace(generation="a"*64, media_ro=False)
        platform.media_gateway = Mock()
        with patch("media_ro.MediaPin") as cls:
            pin = cls.return_value
            pin.acquire.return_value = "readonly-bind"
            platform.prepare_editorial_pin()
            platform.prepare_editorial_pin()
            pin.acquire.assert_called_once()
            self.assertEqual(platform.media_bind_option, "readonly-bind")
            self.assertTrue(platform.navigation_view.media_ro)
            platform.release_media()
            pin.release.assert_called_once()
        platform = Systemd(Path("/tmp"))
        platform.navigation_view = SimpleNamespace(generation="a"*64, media_ro=False)
        platform.media_gateway = Mock()
        with patch("media_ro.MediaPin") as cls:
            cls.return_value.acquire.side_effect = ProtocolError("timeout", code="IPC_UNCERTAIN")
            platform.prepare_editorial_pin()
            platform.prepare_editorial_pin()
            cls.return_value.acquire.assert_called_once()
            self.assertFalse(platform.navigation_view.media_ro)
            self.assertIsNone(platform.media_bind_option)

    def test_mismatched_mixed_view_does_not_pin(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from supervisor import Systemd
        platform = Systemd(Path("/tmp"))
        platform.navigation_view = SimpleNamespace(generation="a"*64)
        platform.mixed_session = SimpleNamespace(navigation=object())
        platform.media_gateway = Mock()
        with patch("media_ro.MediaPin") as cls:
            platform.prepare_editorial_pin()
            cls.assert_not_called()

    def test_failed_pre_frontend_handoff_releases_early_pin(self):
        from tempfile import TemporaryDirectory
        from supervisor import Journal, Supervisor, Systemd
        with TemporaryDirectory() as work:
            platform = Systemd(Path(work))
            journal = Journal(Path(work) / "journal", boot_id=str(uuid4()))
            platform.preflight = Mock()
            pin = Mock()
            def stop():
                platform.media_pin = pin
                raise RuntimeError("controlled failure")
            platform.stop_kodi = Mock(side_effect=stop)
            session = Supervisor(journal, platform)
            session.restore = Mock(return_value=False)
            self.assertFalse(session.run())
            pin.release.assert_called_once()
            self.assertIsNone(platform.media_pin)
            self.assertFalse(journal.state["frontend_pending"])
            session.restore.assert_called_once_with(True, defer_release=False)
