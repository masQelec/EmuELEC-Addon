"""Contract and failure-boundary tests; no protected game data or live device."""
import copy
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import arcade_cache as cache
from arcade_progress import panel_frame
from direct_content import EXTENSION, ROOT
from gaming_mixed import Mixed
from gaming_session import Session, recover
from gaming_v1 import ProtocolError
from test_direct_rc5_consumer import BOOT, SESSION, LIBRARY, GENERATION, REV, D, mixed_view, response

RID = "aaaaaaaa-1111-4333-8444-eeeeeeeeeeee"
SELECT = {"library": LIBRARY, "generation": GENERATION, "system": "mame",
          "game": "gc-" + "0"*32, "reservation": RID}
ROW = {"format": "zip", "romset": "fbneo", "content_set": True}
BASE = {"version": "gaming-mixed/1", "boot": BOOT, "session": SESSION, **SELECT,
        "strategy": "REMOTE_READ"}


def capabilities():
    caps = response()
    caps["extensions"] += [cache.EXTENSION]
    caps["limits"].update(cache.LIMITS)
    caps["cache_root"] = str(cache.CACHE_ROOT)
    return caps


def backing(digest="a"*64):
    return {"type": "LOCAL_CACHE", "source": str(cache.CACHE_ROOT / digest), "sha256": digest,
            "mount_id": "23", "identity": {"device": "100", "inode": "200",
                                            "mtime_ns": "300", "ctime_ns": "400"}}


def resource(name="demo.zip", kind="primary", local=True, length=1234):
    result = {"path": "roms/mame/" + name, "kind": kind, "bytes": length,
              "revision": REV, "sha256": None, "strategy": "REMOTE_READ"}
    if local:
        result["backing"] = backing()
    return result


def offer():
    files = [resource(), resource("parent.zip", "parent"),
             resource("neogeo.zip", "arcade_bios"),
             resource("demo/disc.chd", "chd", False),
             {"path": "bios/neogeo.zip", "kind": "bios", "bytes": 100,
              "revision": REV, "sha256": D, "strategy": "LOCAL_TECHNICAL"}]
    return {**BASE, "result": "OFFERED", "bytes": 1234, "expires_at": 180,
            "content_set": True, "content_digest": D, "cache_digest": cache.cache_digest(
                BOOT, SESSION, RID, D, files), "mode": "DIRECT_CONTENT",
            "source": str(ROOT / files[0]["path"]), "entrypoint": files[0]["path"],
            "romset": "fbneo", "files": files}


def prepared(result="PREPARED"):
    data = offer()
    return {key: data[key] for key in (*BASE, "bytes", "expires_at", "content_set",
                "content_digest", "cache_digest")} | {"result": result}


def active(result="PREPARING", phase="FETCHING"):
    return {**BASE, "result": result,
            "progress": {"phase": phase, "files_total": 3, "files_ready": 1,
                         "bytes_total": 5000, "bytes_ready": 1234, "bytes_inflight": 100}}


class Contract(unittest.TestCase):
    def client(self, exchange=lambda *_: None):
        client = Mixed(exchange, BOOT, SESSION, clock=lambda: 100)
        client.direct_content = client.arcade_cache = True
        return client

    def test_explicit_negotiation_and_view_echo(self):
        requests = []
        def exchange(payload, timeout):
            request = json.loads(payload)
            requests.append(request)
            data = (capabilities() if request["operation"] == "capabilities"
                    else dict(mixed_view(True, "mame"), extensions=[EXTENSION, cache.EXTENSION]))
            return json.dumps(data).encode()
        client = Mixed(exchange, BOOT, SESSION, clock=lambda: 100)
        self.assertTrue(client.enabled())
        self.assertTrue(client.arcade_cache)
        self.assertTrue(client.open().direct)
        self.assertEqual([r["extensions"] for r in requests], [[EXTENSION, cache.EXTENSION]]*2)
        client.exchange = lambda *_: json.dumps(mixed_view(True)).encode()
        with self.assertRaises(ProtocolError):
            client.open()

    def test_malformed_accepted_capabilities_fail_closed(self):
        for bad in ({"cache_root": "/tmp/evil"}, {"limits": response()["limits"]},
                    {"extensions": [cache.EXTENSION]}, {"extensions": 7}):
            client = Mixed(lambda *_: json.dumps({**capabilities(), **bad}).encode(),
                           BOOT, SESSION, clock=lambda: 100)
            with self.subTest(bad=bad), self.assertRaises(ProtocolError):
                client.enabled()
            self.assertFalse(client.arcade_cache)

    def test_legacy_reopens_without_cache(self):
        requests = []
        def exchange(payload, timeout):
            request = json.loads(payload)
            requests.append(request)
            if request["operation"] == "capabilities":
                return json.dumps(response()).encode()
            return json.dumps(mixed_view(True)).encode()
        client = Mixed(exchange, BOOT, SESSION, clock=lambda: 100)
        self.assertTrue(client.enabled())
        self.assertFalse(client.arcade_cache)
        self.assertTrue(client.open().direct)
        self.assertEqual(requests[1]["extensions"], [EXTENSION])

    def test_rc17_generic_rejection_renegotiates_but_busy_does_not(self):
        requests = []
        def exchange(payload, timeout):
            request = json.loads(payload)
            requests.append(request)
            data = ({"version": "gaming-mixed/1", "result": "BLOCKED",
                     "reason": "CONTROLLER_UNVERIFIED"} if len(requests) == 1 else response())
            return json.dumps(data).encode()
        client = Mixed(exchange, BOOT, SESSION, clock=lambda: 100)
        self.assertTrue(client.enabled())
        self.assertFalse(client.arcade_cache)
        self.assertEqual(len(requests), 2)
        busy = Mock(return_value=b'{"version":"gaming-mixed/1","result":"BLOCKED","reason":"BUSY"}')
        client = Mixed(busy, BOOT, SESSION, clock=lambda: 100)
        self.assertFalse(client.enabled())
        self.assertEqual(busy.call_count, 1)

    def test_offer_preserves_paths_and_requires_all_zip_backings(self):
        client = self.client()
        expected = client.prepared(prepared(), SELECT)
        data = offer()
        detail = client.offered(data, SELECT, expected, Path("/unused"), row=ROW)
        self.assertEqual(detail["files"], tuple(data["files"]))
        self.assertEqual(detail["engine"], "fbneo")
        self.assertEqual(detail["entrypoint"], data["entrypoint"])
        self.assertEqual(len(expected), 4)
        for modify in (
            lambda files: files[1].pop("backing"),
            lambda files: files[3].update(backing=backing()),
            lambda files: files[4].update(backing=backing()),
            lambda files: files[0]["backing"].update(source="/tmp/rogue"),
            lambda files: files[0]["backing"].update(mount_id=23),
            lambda files: files[0]["backing"]["identity"].update(inode="000200"),
            lambda files: files[0]["backing"]["identity"].update(device="1"*30),
            lambda files: files[1].update(path="roms/neogeo/parent.zip"),
            lambda files: files[1].update(path=files[0]["path"]),
        ):
            data = offer()
            modify(data["files"])
            # Even a recomputed cache digest cannot authorize an invalid closure.
            data["cache_digest"] = cache.cache_digest(BOOT, SESSION, RID, D, data["files"])
            with self.subTest(data=data), self.assertRaises(ProtocolError):
                client.offered(data, SELECT, (1234, None, D, data["cache_digest"]), Path("/unused"), row=ROW)

    def test_digest_continuity_and_no_unnegotiated_backing(self):
        client = self.client()
        data = offer()
        original = client.prepared(prepared(), SELECT)
        data["files"][0]["backing"]["identity"]["inode"] = "900"
        with self.assertRaises(ProtocolError):
            client.offered(data, SELECT, original, Path("/unused"), row=ROW)
        for change in ({"cache_digest": "0"*64}, {"reservation": BOOT},
                       {"content_digest": "1"*64}):
            changed = {**prepared("RUNNING"), **change}
            if "reservation" in change:
                with self.assertRaises(ProtocolError):
                    client.prepared(changed, SELECT, "RUNNING")
            else:
                self.assertNotEqual(client.prepared(changed, SELECT, "RUNNING"), original)
        client.arcade_cache = False
        with self.assertRaises(ProtocolError):
            client.prepared(prepared(), SELECT)
        client.arcade_cache = True
        legacy = prepared()
        del legacy["cache_digest"]
        with self.assertRaises(ProtocolError):
            client.prepared(legacy, SELECT)

    def test_progress_requires_full_identity_and_valid_counts(self):
        client = self.client()
        self.assertEqual(client.progress(active(), SELECT)["files_ready"], 1)
        for bad in ({"bytes_inflight": 100000}, {"files_ready": True},
                    {"files_total": None}, {"phase": "UNKNOWN"}):
            data = active()
            data["progress"].update(bad)
            with self.assertRaises(ProtocolError):
                client.progress(data, SELECT)
        for key in ("boot", "session", "reservation", "game", "generation", "library", "system"):
            with self.assertRaises(ProtocolError):
                client.progress({**active(), key: "wrong"}, SELECT)

    def test_expired_running_is_not_a_release_authorization(self):
        client = self.client()
        self.assertEqual(client.prepared({**prepared("RUNNING"), "expires_at": 90},
                                         SELECT, "RUNNING")[-1], offer()["cache_digest"])
        with self.assertRaises(ProtocolError):
            client.prepared({**prepared(), "expires_at": 90}, SELECT)


class Lifecycle(unittest.TestCase):
    def setup_session(self, replies):
        self.calls, self.now = [], 100
        remaining = iter(replies)
        def exchange(payload, timeout):
            request = json.loads(payload)
            self.calls.append(request)
            value = next(remaining)
            if isinstance(value, Exception):
                raise value
            return json.dumps(value).encode()
        client = Mixed(exchange, BOOT, SESSION, clock=lambda: self.now)
        client.direct_content = client.arcade_cache = True
        session = Session.__new__(Session)
        session.client = client
        session.journal = Mock()
        session.journal.state = {"phase": "RUNNING", "mixed_reservation": RID, "mixed_cache": True}
        platform = Mock()
        platform.kodi_state.return_value = "stopped"
        platform.unit_status.side_effect = lambda unit: ("inactive", "0") if unit == "masqelec-retro-game.service" else ("active", "1")
        return session, platform

    def sleep(self, seconds):
        self.now += seconds

    def test_preparing_then_prepared_uses_status_not_second_prepare(self):
        session, platform = self.setup_session([active(), active(), prepared()])
        report = Mock()
        with patch("gaming_session.time.sleep", side_effect=self.sleep):
            self.assertEqual(session.arcade_prepare(platform, SELECT, report, lambda: False), prepared())
        self.assertEqual([q["operation"] for q in self.calls], ["prepare", "status", "status"])
        self.assertTrue(all(q["reservation"] == RID for q in self.calls))
        report.assert_any_call("FETCHING", active()["progress"])
        session.journal.write.assert_not_called()

    def test_lost_prepare_resolves_status_without_replay(self):
        session, platform = self.setup_session([ProtocolError("lost", code="IPC_UNCERTAIN"),
                                                active(), prepared()])
        with patch("gaming_session.time.sleep", side_effect=self.sleep):
            self.assertEqual(session.arcade_prepare(platform, SELECT, Mock(), lambda: False), prepared())
        self.assertEqual([q["operation"] for q in self.calls], ["prepare", "status", "status"])

    def test_cancel_waits_for_terminal_and_uses_same_reservation(self):
        session, platform = self.setup_session([active(), active("CANCELLING"), {"version": "gaming-mixed/1", "result": "CANCELLED"}])
        with patch("gaming_session.time.sleep", side_effect=self.sleep), patch("gaming_session.clear") as clear:
            self.assertIsNone(session.arcade_prepare(platform, SELECT, Mock(),
                                                     Mock(side_effect=[False, True])))
            clear.assert_called_once_with(session.journal, RID)
        self.assertEqual([q["operation"] for q in self.calls], ["prepare", "cancel", "status"])

    def test_cancel_before_any_dispatch_is_local_only(self):
        session, platform = self.setup_session([])
        with patch("gaming_session.clear") as clear:
            self.assertIsNone(session.arcade_prepare(platform, SELECT, Mock(), lambda: True))
            clear.assert_called_once_with(session.journal, RID)
        self.assertEqual(self.calls, [])

    def test_failed_identity_checked_before_retiring_journal(self):
        for valid in (True, False):
            terminal = {**BASE, "result": "FAILED", "reason": "CACHE_ENOSPC"}
            if not valid:
                terminal["reservation"] = BOOT
            session, platform = self.setup_session([terminal])
            with patch("gaming_session.clear") as clear:
                if valid:
                    self.assertIsNone(session.arcade_prepare(platform, SELECT, Mock(), lambda: False))
                    clear.assert_called_once_with(session.journal, RID)
                else:
                    with self.assertRaises(ProtocolError):
                        session.arcade_prepare(platform, SELECT, Mock(), lambda: False)
                    clear.assert_not_called()

    def test_timeout_unknown_never_clears(self):
        session, platform = self.setup_session([active(), active("CANCELLING")])
        def advance(_):
            self.now += 1000
        with patch("gaming_session.time.sleep", side_effect=advance), patch("gaming_session.clear") as clear:
            with self.assertRaises(ProtocolError):
                session.arcade_prepare(platform, SELECT, Mock(), lambda: False)
            clear.assert_not_called()
        self.assertEqual([q["operation"] for q in self.calls], ["prepare", "cancel"])

    def test_reconcile_unknown_keeps_arcade_journal(self):
        session, platform = self.setup_session([{"version": "gaming-mixed/1", "result": "BLOCKED",
                                                "reason": "RESERVATION_UNKNOWN"}])
        with patch("path_trust.read_mounts", return_value=[]), patch("gaming_session.clear") as clear:
            with self.assertRaises(ProtocolError):
                recover(session.client, session.journal, platform)
            clear.assert_not_called()


class LocalProof(unittest.TestCase):
    def test_hash_exact_file_before_bind(self):
        # A simulated trusted mount, real file descriptor and real hash I/O.
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "objects"
            root.mkdir(mode=0o700)
            payload = b"synthetic ZIP fixture, not a game"
            digest = hashlib.sha256(payload).hexdigest()
            obj = root / digest
            obj.write_bytes(payload)
            obj.chmod(0o444)
            info = obj.stat()
            declared = resource(length=len(payload))
            declared["backing"] = {"type": "LOCAL_CACHE", "source": str(obj), "sha256": digest,
                "mount_id": "23", "identity": {k: str(v) for k, v in zip(cache.IDENTITY_FIELDS,
                    (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns))}}
            mount = SimpleNamespace(fs="ext4", mount_id=23)
            proof = {p: (mount, 0, 0o700, 0) for p in (root, root.parent)}

            @contextmanager
            def tree_open():
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    yield fd, proof
                finally:
                    os.close(fd)

            real_fstat = os.fstat
            def fstat(fd):
                st = real_fstat(fd)
                return SimpleNamespace(**{key: getattr(st, key) for key in
                    ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns", "st_mode")},
                    st_uid=0)
            with patch.object(cache, "CACHE_ROOT", root), patch.object(cache, "TrustedTree") as trust, \
                 patch.object(cache, "descriptor_mount", return_value=23), patch.object(cache.os, "fstat", side_effect=fstat):
                trust.return_value.open.side_effect = tree_open
                with cache.open_cached(declared) as fd:
                    self.assertEqual(os.pread(fd, len(payload), 0), payload)
                broken = copy.deepcopy(declared)
                broken["backing"]["identity"]["inode"] = "0"
                with self.assertRaises(PermissionError), cache.open_cached(broken):
                    pass
                # Same size and a newly described inode revision still cannot
                # satisfy the old object-name/content hash.
                obj.chmod(0o644)
                obj.write_bytes(b"x" * len(payload))
                obj.chmod(0o444)
                st = obj.stat()
                declared["backing"]["identity"].update(mtime_ns=str(st.st_mtime_ns),
                                                        ctime_ns=str(st.st_ctime_ns))
                with self.assertRaises(PermissionError), cache.open_cached(declared):
                    pass

    def test_bound_local_inode_ro_and_distinct_mount_id(self):
        with tempfile.TemporaryDirectory() as work:
            obj = Path(work) / "bound.zip"
            obj.write_bytes(b"fixture")
            obj.chmod(0o444)
            info = obj.stat()
            declared = resource(length=info.st_size)
            declared["backing"]["identity"] = dict(zip(cache.IDENTITY_FIELDS,
                map(str, (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns))))
            mount = SimpleNamespace(target=obj, fs="ext4", readonly=True, mount_id=42)
            real_fstat = os.fstat
            def fstat(fd):
                st = real_fstat(fd)
                return SimpleNamespace(**{key: getattr(st, key) for key in
                    ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns", "st_mode")},
                    st_uid=0)
            with patch.object(cache, "read_mounts", return_value=[mount]), \
                 patch.object(cache, "descriptor_mount", return_value=42), \
                 patch.object(cache.os, "fstat", side_effect=fstat), \
                 patch.object(cache.os, "fstatvfs", return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
                cache.verify_cached_bound(obj, declared)
                mount.readonly = False
                with self.assertRaises(PermissionError):
                    cache.verify_cached_bound(obj, declared)
                mount.readonly = True
                declared["backing"]["identity"]["inode"] = "0"
                with self.assertRaises(PermissionError):
                    cache.verify_cached_bound(obj, declared)

    def test_progress_bar_is_bounded(self):
        width, height = 100, 30
        image = b"\0" * width * height * 4
        frame = panel_frame(image, width, height, active()["progress"])
        self.assertEqual(len(frame), len(image))
        self.assertNotEqual(frame, image)


if __name__ == "__main__":
    unittest.main()
