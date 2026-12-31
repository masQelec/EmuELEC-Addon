"""Cloud fa1d539d status/changes/view contract; no physical Cloud required."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from cloud_navigation import Navigation, VERSION
from gaming_mixed import canonical
from gaming_v1 import ProtocolError
from navigation_cache import Cache
from persistent_library import stamp
from test_r32_persistent import response

A, B, C = ("gc-" + value * 32 for value in "abc")


def row(title):
    return dict(platform="gba", format="gba", title=title, description="", images={},
                availability="UNVERIFIED")


def snapshot(revision, games):
    result = response(revision)
    result["view"]["index"]["games"] = games
    raw = canonical(result["view"]["index"])
    result["view"]["manifest"].update(bytes=len(raw), generation=hashlib.sha256(raw).hexdigest())
    return result


def status(doc):
    m = doc["view"]["manifest"]
    return dict(version=VERSION, result="OK", manifest=m, native=False,
                editorial_revision=m["revision"], native_revision=None)


class Incremental(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Cache(Path(temp.name)/"cache")
        self.base = snapshot(17, {A: row("One"), B: row("Two")})
        self.next = snapshot(18, {A: row("Changed"), C: row("Three")})
        Navigation(None, self.base)
        self.cache.save_view(self.base)
        self.gateway = Mock()
        self.gateway.supports_navigation_incremental.return_value = True
        self.gateway.navigation_status.return_value = status(self.base)
        self.gateway.navigation_view.return_value = self.next

    def delta(self):
        self.gateway.navigation_status.return_value = status(self.next)
        self.gateway.navigation_changes.return_value = dict(version=VERSION, result="OK",
            manifest=self.next["view"]["manifest"], upsert={A: row("Changed"), C: row("Three")},
            removed=[B])

    def test_warm_status_only_no_rehash_no_rewrite(self):
        old = stamp(self.cache.path/"view.json")
        with patch("cloud_navigation.canonical", side_effect=AssertionError("rehash")):
            view = self.cache.sync(self.gateway)
        self.gateway.navigation_status.assert_called_once_with()
        self.gateway.navigation_changes.assert_not_called()
        self.gateway.navigation_view.assert_not_called()
        self.assertEqual(stamp(self.cache.path/"view.json"), old)
        self.assertFalse(view.offline_cache)
        self.assertEqual(view.storage, "UNVERIFIED")
        self.assertEqual(view.games, self.base["view"]["index"]["games"])

    def test_delta_add_modify_remove_and_commit(self):
        self.delta()
        view = self.cache.sync(self.gateway)
        self.assertEqual(view.games, self.next["view"]["index"]["games"])
        self.assertEqual(view.revision, 18)
        self.gateway.navigation_changes.assert_called_once_with(self.base["view"]["manifest"]["generation"])
        self.gateway.navigation_view.assert_not_called()
        self.assertEqual(self.cache.offline().games, view.games)

    def test_bad_delta_falls_back_to_conditional_view(self):
        self.delta()
        self.gateway.navigation_changes.return_value["upsert"][A] = row("Corrupt")
        view = self.cache.sync(self.gateway)
        self.gateway.navigation_view.assert_called_once_with(self.base["view"]["manifest"]["generation"])
        self.assertEqual(view.games, self.next["view"]["index"]["games"])

    def test_bad_snapshot_never_commits(self):
        self.delta()
        self.gateway.navigation_changes.return_value["removed"] = [B, B]
        invalid = copy.deepcopy(self.next)
        invalid["view"]["manifest"]["bytes"] += 1
        self.gateway.navigation_view.return_value = invalid
        before = stamp(self.cache.path/"view.json")
        with self.assertRaises(ValueError):
            self.cache.sync(self.gateway)
        self.assertEqual(stamp(self.cache.path/"view.json"), before)
        self.assertEqual(self.cache.offline().revision, 17)

    def test_missing_transition(self):
        self.delta()
        self.gateway.navigation_changes.return_value = dict(version=VERSION, result="SNAPSHOT_REQUIRED",
            manifest=self.next["view"]["manifest"])
        self.assertEqual(self.cache.sync(self.gateway).revision, 18)

    def test_same_index_new_revision_requires_exact_binding(self):
        new = snapshot(18, self.base["view"]["index"]["games"])
        self.gateway.navigation_status.return_value = status(new)
        unchanged = dict(version=VERSION, result="UNCHANGED", manifest=new["view"]["manifest"])
        self.gateway.navigation_changes.return_value = unchanged
        self.gateway.navigation_view.return_value = unchanged
        self.assertEqual(self.cache.sync(self.gateway).revision, 18)
        self.assertEqual(self.cache.offline().revision, 18)

    def test_rollback_and_conflict_rejected(self):
        for invalid in (snapshot(16, {}), snapshot(17, {})):
            self.gateway.navigation_status.return_value = status(invalid)
            with self.assertRaises(ValueError):
                self.cache.sync(self.gateway)
        self.gateway.navigation_changes.assert_not_called()
        self.gateway.navigation_view.assert_not_called()

    def test_offline_blocked_keeps_last_generation(self):
        self.gateway.navigation_status.return_value = dict(version=VERSION, result="BLOCKED")
        with self.assertRaises(ProtocolError):
            self.cache.sync(self.gateway)
        offline = self.cache.offline()
        self.assertTrue(offline.offline_cache)
        self.assertEqual(offline.storage, "OFFLINE")
        self.assertEqual(offline.revision, 17)
        self.gateway.navigation_view.assert_not_called()

    def test_legacy_and_capability_loss(self):
        self.gateway.supports_navigation_incremental.return_value = False
        self.assertEqual(self.cache.sync(self.gateway).revision, 18)
        self.gateway.navigation_status.assert_not_called()
        self.gateway.supports_navigation_incremental.return_value = True
        self.gateway.navigation_status.side_effect = ProtocolError("old", code="PROTOCOL_UNAVAILABLE")
        self.assertEqual(self.cache.sync(self.gateway).revision, 18)

    def test_unaccredited_or_changed_file_is_verified(self):
        (self.cache.path/"view-receipt.json").unlink()
        with patch("cloud_navigation.canonical", wraps=canonical) as verify:
            self.cache.sync(self.gateway)
            verify.assert_called_once()
        data = (self.cache.path/"view.json").read_bytes()
        (self.cache.path/"view.json").write_bytes(data.replace(b"One", b"Bad"))
        with self.assertRaises(ValueError):
            self.cache.offline()

    def test_cold_snapshot(self):
        (self.cache.path/"view.json").unlink()
        self.gateway.navigation_status.return_value = status(self.next)
        view = self.cache.sync(self.gateway)
        self.gateway.navigation_view.assert_called_once_with(None)
        self.assertEqual(view.revision, 18)

    def test_status_not_storage_or_native_authority(self):
        self.gateway.navigation_status.return_value = status(self.base)
        view = self.cache.sync(self.gateway)
        self.assertIsNone(view.native_admitted)
        self.assertFalse(view.native_owner_live())
        self.assertTrue(view.native_status_known)
        self.assertIsNone(view.native_status_revision)
        document, _ = view.document(Path("/run"), can_resolve=False)
        self.assertTrue(all(r["strategy"] is None for r in document["systems"]["gba"].values()))


    def test_storage_observation_requires_matching_mixed_pin(self):
        from gaming_mixed import PinnedView
        from gaming_session import Session
        view = self.cache.sync(self.gateway)
        client = Mock(preparation=("REMOTE_READ",), direct_content=False)
        pinned = PinnedView(view.library, view.generation, 999, {}, "MOUNT_UNAVAILABLE")
        session = Session(client, pinned, Mock(), navigation=view, engine_records={})
        self.assertEqual(view.storage, "MOUNT_UNAVAILABLE")
        self.assertEqual(session.tokens, {})
        unrelated = PinnedView(view.library, "f"*64, 999, {}, "OFFLINE")
        with self.assertRaises(ProtocolError):
            Session(client, unrelated, Mock(), navigation=view, engine_records={})

    def test_native_status_revision_mismatch_stays_hold(self):
        native = dict(platform="ports", format="native", title="Port", description="",
                      images={}, availability="UNVERIFIED", resource_revision="f"*64)
        doc = snapshot(18, {A: native})
        self.gateway.navigation_status.return_value = dict(status(doc), native=True, native_revision="f"*64)
        self.gateway.navigation_changes.return_value = dict(version=VERSION, result="SNAPSHOT_REQUIRED",
                                                            manifest=doc["view"]["manifest"])
        self.gateway.navigation_view.return_value = doc
        view = self.cache.sync(self.gateway)
        self.gateway.native_catalog.return_value = Mock(revision="e"*64)
        with self.assertRaises(ValueError):
            view.bind_native(self.gateway, cache=self.cache)
        self.assertIsNone(view.authenticated_native)
        self.assertIsNone(view.native_binding)


class Wire(unittest.TestCase):
    def test_gateway_lanes_and_payloads(self):
        from gaming_ipc import Gateway, Lane, REQUIRED, NAVIGATION_INCREMENTAL, NAVIGATION, BULK
        gateway = Gateway.__new__(Gateway)
        gateway.control, gateway.bulk = Mock(), Mock()
        for lane in (gateway.control, gateway.bulk):
            lane.capabilities = {"protocols": {NAVIGATION: list(REQUIRED[NAVIGATION] | NAVIGATION_INCREMENTAL)}}
        self.assertTrue(gateway.supports_navigation_incremental())
        digest = "f"*64
        gateway.navigation_status()
        gateway.control.request.assert_called_once_with(NAVIGATION, {"operation":"status"}, 2)
        gateway.navigation_changes(digest)
        gateway.bulk.request.assert_called_with(NAVIGATION, {"operation":"changes","generation":digest}, 30)
        gateway.navigation_view(digest)
        gateway.bulk.request.assert_called_with(NAVIGATION, {"operation":"view","generation":digest}, 30)
        self.assertIn((NAVIGATION,"changes"), BULK)
        self.assertNotIn((NAVIGATION,"status"), BULK)
        gateway.bulk.capabilities["protocols"][NAVIGATION] = list(REQUIRED[NAVIGATION])
        self.assertFalse(gateway.supports_navigation_incremental())

    def test_reconnect_to_legacy_rejects_optional_requests_before_dispatch(self):
        from gaming_ipc import Lane, SOCKET, REQUIRED, NAVIGATION
        lane = Lane(SOCKET)
        def connect():
            lane.capabilities = {"protocols": {NAVIGATION: list(REQUIRED[NAVIGATION])}}
        with patch.object(lane,"_connect",side_effect=connect), patch.object(lane,"_roundtrip") as send:
            for request in ({"operation":"status"}, {"operation":"changes","generation":"f"*64},
                            {"operation":"view","generation":"f"*64}):
                with self.assertRaises(ProtocolError) as error:
                    lane.request(NAVIGATION, request, 2)
                self.assertEqual(error.exception.code, "PROTOCOL_UNAVAILABLE")
            send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
