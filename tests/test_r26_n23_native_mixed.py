"""E2/G3 synthetic cross-project contract fixtures; no active Cloud or device."""
from base64 import b64encode
from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
import os
import shutil
import stat
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import test_r26_n23_native_catalog as fixture
from cloud_navigation import Navigation
from gaming_mixed import PinnedView, canonical, VERSION
from gaming_session import accept_attachment
from gaming_v1 import ProtocolError
from native_cloud_catalog import authenticate, canonical as native_canonical, DOMAIN, LIBRARY, sha
from native_registry import GALAXY_ID, native_identity
import native_mixed as nm
import native_session

VARIANT = fixture.VARIANT
BOOT = "11111111-2222-4333-8444-555555555555"
SESSION = "22222222-3333-4444-8555-666666666666"


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.folder = Path(cls.tmp.name)
        cls.private, cls.public = cls.folder/"private.pem", cls.folder/"public.pem"
        subprocess.run(["/usr/bin/openssl","genpkey","-algorithm","ED25519","-out",str(cls.private)],
                       check=True,capture_output=True)
        subprocess.run(["/usr/bin/openssl","pkey","-in",str(cls.private),"-pubout","-out",str(cls.public)],
                       check=True,capture_output=True)

    def setUp(self):
        files = {"gamedata/.prepared":fixture.MARKER,"embedded/empty":b""}
        self.port = fixture.port(fixture.inventory(files, ("gamedata","embedded","embedded/empty-dir")))
        self.game = nm.navigation_id(LIBRARY, GALAXY_ID, VARIANT)
        row = dict(platform="ports",format="native",title="Fixture",description="",images={},
                   availability="UNVERIFIED",resource_revision=self.port["revision"])
        index = dict(schema="gaming-navigation/1",library=LIBRARY,games={self.game:row})
        raw = canonical(index)
        binding = dict(schema=index["schema"],library=LIBRARY,revision=3,bytes=len(raw),generation=sha(raw))
        self.nav = Navigation(None,dict(version=index["schema"],result="OK",storage="UNVERIFIED",
                                        view=dict(manifest=binding,index=index)))
        body = dict(schema="gaming-native-catalog/1",navigation=binding,port=self.port)
        msg = self.folder/"message"
        msg.write_bytes(DOMAIN + sha(native_canonical(body)).encode("ascii"))
        sig = subprocess.run(["/usr/bin/openssl","pkeyutl","-sign","-inkey",str(self.private),
                              "-rawin","-in",str(msg)],check=True,capture_output=True).stdout
        self.catalog = authenticate(dict(body=body,signature=b64encode(sig).decode()),binding,
                                    key_reader=self.public.read_bytes)
        self.pinned = PinnedView(LIBRARY,binding["generation"],1000,{"ports":{self.game:
            dict(format="native",romset=None,content_set=False,
                 strategy="REMOTE_READ",availability="UNVERIFIED")}}, "UNVERIFIED",True)
        self.selection = nm.Selection.bind(self.catalog,self.nav,self.pinned,"Amlogic-ng.arm",10)

    def caps(self):
        return dict(version=VERSION,result="OK",extensions=[nm.EXTENSION],capabilities=[VERSION],
                    gaming=1,preparation=["REMOTE_READ"],native_limits=deepcopy(nm.LIMITS))

    def reply(self, result, **extra):
        return dict(version=VERSION,result=result,boot=BOOT,session=SESSION,extensions=[nm.EXTENSION],
                    **self.selection.fields, **extra)

    def active(self, result, **extra):
        return self.reply(result,strategy="REMOTE_READ",bytes=self.selection.total_bytes,expires_at=100,**extra)

    def projection(self):
        return dict(root=str(nm.projection_path(self.selection.reservation)),mount_id=42,
                    integrity="FILE_SHA256",readonly=True,noexec=True,nosuid=True,nodev=True,
                    resource_revision=self.selection.revision,manifest_digest=self.selection.manifest_digest)

    def mountinfo(self, *, flags="ro,nosuid,nodev,noexec", source=None, fs="fuse.pyfuse3"):
        path = nm.projection_path(self.selection.reservation)
        return ("1 0 0:1 / / rw - ext4 root rw\n"
                f"42 1 0:42 / {path} {flags} - {fs} {source or nm.projection_source(self.selection.reservation)} ro\n")

    def client(self, replies):
        client = Mock(boot=BOOT,session=SESSION)
        client.clock.return_value = 10
        client.call.side_effect = replies
        return client

    def journal(self):
        j = Mock()
        j.state = dict(phase="RUNNING",cloud_boot=BOOT,cloud_session=SESSION,mixed_reservation=None)
        j.write.side_effect = lambda phase, **values: j.state.update(phase=phase,**values)
        return j

    def g8c_view(self):
        programs = {"nes": {"gc-" + "a"*32: dict(metadata={"title":"ROM"},images={},
                    format="nes",romset=None,content_set=False,strategy="REMOTE_READ",
                    availability="UNVERIFIED")}}
        ordinary = PinnedView(LIBRARY,self.nav.generation,1000,programs,"UNVERIFIED",True)
        rows = deepcopy(programs)
        rows["ports"] = {self.game:{**self.pinned.platforms["ports"][self.game],
                                    "metadata":{"title":"Fixture"},"images":{}}}
        body = dict(library=LIBRARY,generation=self.nav.generation,platforms=rows)
        result = dict(version=VERSION,result="OK",boot=BOOT,session=SESSION,
                      extensions=[nm.EXTENSION],**body,digest=sha(canonical(body)),
                      expires_at=1000,storage="UNVERIFIED")
        return ordinary, result

    def test_g8c_wire_explicit_view_and_ordinary_pin(self):
        from gaming_mixed import Mixed
        import json
        ordinary, reply = self.g8c_view()
        calls = []
        def exchange(raw, timeout):
            request = json.loads(raw)
            calls.append(request)
            return canonical(self.caps() if request["operation"] == "capabilities" else reply)
        mixed = Mixed(exchange, BOOT, SESSION, clock=lambda: 10)
        mixed.direct_content = mixed.arcade_cache = True
        pinned = nm.explicit_view(mixed,ordinary,self.catalog,self.nav,"Amlogic-ng.arm")
        self.assertIn(self.game,pinned.platforms["ports"])
        self.assertEqual(calls, [
            {"version":VERSION,"operation":"capabilities","extensions":[nm.EXTENSION]},
            {"version":VERSION,"operation":"view","extensions":[nm.EXTENSION],
             "boot":BOOT,"session":SESSION}])
        self.assertNotIn("ports",ordinary.platforms)
        self.assertTrue(mixed.arcade_cache)

    def test_g8c_reject_mutated_pin_and_no_grant(self):
        ordinary, response = self.g8c_view()
        for change in ({"boot":SESSION},{"expires_at":999},{"digest":"a"*64},
                       {"extensions":[]},{"result":"BLOCKED"}):
            client = self.client([self.caps(),dict(response,**change)])
            client.direct_content = True
            with self.assertRaises(ProtocolError):
                nm.explicit_view(client,ordinary,self.catalog,self.nav,"Amlogic-ng.arm")
        client = self.client([dict(result="BLOCKED")])
        client.direct_content = True
        self.assertIsNone(nm.explicit_view(client,ordinary,self.catalog,self.nav,"Amlogic-ng.arm"))
        self.assertEqual(client.call.call_count,1)
        client.direct_content = False
        self.assertIsNone(nm.explicit_view(client,ordinary,self.catalog,self.nav,"Amlogic-ng.arm"))

    def test_session_native_admission_routes_stable_token(self):
        from gaming_session import Session
        from dispatcher import select, key_for
        from library import combine
        from native_library import bind_catalog, unify
        from types import SimpleNamespace
        import hashlib
        ordinary, response = self.g8c_view()
        client = self.client([self.caps(),response])
        client.direct_content = True
        client.preparation = ("REMOTE_READ",)
        self.nav.native_binding = bind_catalog(self.nav,self.catalog)
        self.nav.authenticated_native = self.catalog
        session = Session(client,ordinary,self.journal(),navigation=self.nav,engine_records={})
        session.native_transport = nm.EXTENSION
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"platform.txt").write_text("Amlogic-ng.arm")
            owner = SimpleNamespace(identity="usb-fixture",volume=root,mount_id=9)
            credential = {"secret":"secret","writable":{"usb-fixture":str(root)}}
            platform = SimpleNamespace(root=root,native_session=None,download_pilot=None)
            candidate = Mock(variant=VARIANT)
            with patch("usb_persistence.volume_path",return_value=contextmanager(lambda: iter([None]))()), \
                 patch.object(native_session.CloudNativeSession,"discover_candidate",return_value=candidate), \
                 patch.object(native_session.NativeSession,"discover",return_value=None):
                self.assertTrue(session.admit_native(platform,(),None))
            token = hashlib.sha256(self.selection.identity.encode()).hexdigest()
            self.assertEqual(session.tokens[token],("ports",self.game))
            document,_ = self.nav.document(root,can_resolve=True,remote=True,allowed=set(session.tokens),pinned=ordinary)
            view = SimpleNamespace(library=LIBRARY,directory=root,systems={k:{"games":v} for k,v in document["systems"].items()})
            entries = unify(combine((),cloud=view))
            row = select(entries,token,mixed=True)
            self.assertTrue(row.available)
            self.assertEqual(key_for(row),token)
            with patch.object(native_session.CloudNativeSession,"discover_candidate",return_value=candidate):
                candidate.play_candidate.return_value = True
                self.assertTrue(session.play(platform,"ports",self.game))
                candidate.play_candidate.assert_called_once()

    def test_fix2_slow_grant_to_dispatcher_with_real_mixed_wire(self):
        # G10 authenticates the complete signed index. Model a response that
        # needs 3 seconds, without introducing wall-clock sleeps in regression.
        from gaming_mixed import Mixed
        from gaming_session import Session
        from dispatcher import select, key_for
        from library import combine
        from native_library import unify
        import hashlib
        import json
        ordinary, reply = self.g8c_view()
        calls = []
        def exchange(raw, timeout):
            request = json.loads(raw)
            calls.append((request, timeout))
            if request["operation"] == "capabilities":
                if timeout < 3:
                    raise TimeoutError("signed navigation authentication exceeds deadline")
                return canonical(self.caps())
            self.assertEqual(request["extensions"], [nm.EXTENSION])
            return canonical(reply)
        client = Mixed(exchange, BOOT, SESSION, clock=lambda: 10)
        client.direct_content = client.arcade_cache = True
        client.preparation = ("REMOTE_READ",)
        gateway = Mock()
        gateway.native_catalog.return_value = self.catalog
        self.nav.bind_native(gateway)
        session = Session(client, ordinary, self.journal(), navigation=self.nav, engine_records={})
        session.native_transport = nm.EXTENSION
        token = hashlib.sha256(self.selection.identity.encode()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"platform.txt").write_text("Amlogic-ng.arm")
            platform = SimpleNamespace(root=root, native_session=None, download_pilot=None)
            candidate = Mock(variant=VARIANT)
            def entries(allowed):
                doc, _ = self.nav.document(root, can_resolve=True, remote=True,
                                           allowed=allowed, pinned=ordinary)
                view = SimpleNamespace(library=LIBRARY,directory=root,
                    systems={k:{"games":v} for k,v in doc["systems"].items()})
                return unify(combine((),cloud=view))
            with self.assertRaisesRegex(ValueError, "NATIVE_CLOUD_HOLD"):
                select(entries(set(session.tokens)), token, mixed=True)
            with patch.object(native_session.CloudNativeSession,"discover_candidate",return_value=candidate), \
                 patch.object(native_session.NativeSession,"discover",return_value=None):
                self.assertTrue(session.admit_native(platform, (), None))
                self.assertEqual(session.tokens[token], ("ports", self.game))
                self.assertEqual(key_for(select(entries(set(session.tokens)), token, mixed=True)), token)
                self.assertTrue(session.play(platform,"ports",self.game))
                candidate.play_candidate.assert_called_once()
            self.assertEqual([(r["operation"], t) for r,t in calls],
                             [("capabilities", nm.GRANT_TIMEOUT), ("view", nm.GRANT_TIMEOUT)])
            # A row, grant, or metadata alone cannot publish launch authority.
            with self.assertRaisesRegex(ValueError, "NATIVE_CLOUD_HOLD"):
                select(entries(set(session.tokens)-{token}), token, mixed=True)
            client.clock = lambda: ordinary.expires_at
            with self.assertRaisesRegex(ValueError, "NATIVE_CLOUD_HOLD"):
                select(entries(set(session.tokens)), token, mixed=True)

    def test_fix3_engine_gate_controls_remote_read_after_real_view(self):
        import hashlib
        from dispatcher import select
        from library import combine
        from native_library import bind_catalog, unify
        from gaming_session import Session
        from native_registry import R26_PACKAGED_SHA256
        from native_runtime import ENGINE, LAUNCHER
        for digest in ("a"*64, R26_PACKAGED_SHA256):
            with self.subTest(digest=digest), tempfile.TemporaryDirectory() as tmp:
                ordinary, response = self.g8c_view()
                client = self.client([self.caps(), response])
                client.direct_content = True
                client.preparation = ("REMOTE_READ",)
                self.nav.native_binding = bind_catalog(self.nav, self.catalog)
                self.nav.authenticated_native = self.catalog
                self.nav.native_admitted = None
                session = Session(client, ordinary, self.journal(), navigation=self.nav, engine_records={})
                session.native_transport = nm.EXTENSION
                root = Path(tmp)
                (root/"platform.txt").write_text("Amlogic-ng.arm")
                (root/LAUNCHER).parent.mkdir()
                (root/LAUNCHER).write_bytes(b"R26_N23_NATIVE_ATTACH_V1 R26_N23_INTERNAL_STATE_V1")
                (root/"SHA256SUMS").write_text(f"{digest}  {ENGINE}\n")
                snapshot = {root/ENGINE: object()}
                tree = Mock(root=root)
                @contextmanager
                def opened():
                    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        yield fd, snapshot
                    finally:
                        os.close(fd)
                tree.open.side_effect = opened
                platform = SimpleNamespace(root=root, native_session=None, download_pilot=None)
                token = hashlib.sha256(self.selection.identity.encode()).hexdigest()
                with patch.object(native_session, "bundle", return_value=(tree, snapshot)), \
                     patch.object(native_session.NativeSession, "discover", return_value=None), \
                     patch("builtins.print") as log:
                    if digest == R26_PACKAGED_SHA256:
                        self.assertTrue(session.admit_native(platform, (), None))
                        self.assertEqual(session.tokens[token], ("ports", self.game))
                    else:
                        with self.assertRaises(native_session.NativeCloudEngineDenied):
                            session.admit_native(platform, (), None)
                        log.assert_any_call("R26 NATIVE_RUNTIME=HOLD reason=NATIVE_ENGINE_NOT_ACCREDITED sha256=" + digest, flush=True)
                        self.assertNotIn(token, session.tokens)
                doc, _ = self.nav.document(root, can_resolve=True, remote=True,
                                           allowed=set(session.tokens), pinned=ordinary)
                view = SimpleNamespace(library=LIBRARY, directory=root,
                    systems={k: {"games": v} for k,v in doc["systems"].items()})
                entries = unify(combine((), cloud=view))
                if digest == R26_PACKAGED_SHA256:
                    self.assertTrue(select(entries, token, mixed=True).available)
                else:
                    with self.assertRaisesRegex(ValueError, "NATIVE_CLOUD_HOLD"):
                        select(entries, token, mixed=True)
                self.assertEqual(client.call.call_count, 2)

    def test_fix2_denial_keeps_ordinary_view_and_no_native_token(self):
        from gaming_session import Session
        from native_library import bind_catalog
        ordinary, _ = self.g8c_view()
        client = self.client([dict(version=VERSION,result="BLOCKED",
                                   reason="NATIVE_CAPABILITY_UNAVAILABLE")])
        client.direct_content = True
        client.preparation = ("REMOTE_READ",)
        self.nav.native_binding = bind_catalog(self.nav,self.catalog)
        self.nav.authenticated_native = self.catalog
        session = Session(client,ordinary,self.journal(),navigation=self.nav,engine_records={})
        session.native_transport = nm.EXTENSION
        before = dict(session.tokens)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"platform.txt").write_text("Amlogic-ng.arm")
            with patch.object(native_session.CloudNativeSession,"discover_candidate") as discover, \
                 patch("builtins.print") as log:
                self.assertFalse(session.admit_native(SimpleNamespace(root=root),(),None))
                discover.assert_not_called()
                log.assert_any_call("R26 NATIVE_GRANT=HOLD reason=NATIVE_CAPABILITY_UNAVAILABLE",flush=True)
            self.assertEqual(session.tokens,before)
            doc,_ = self.nav.document(root,can_resolve=True,remote=True,
                                       allowed=set(session.tokens),pinned=ordinary)
            self.assertIsNone(doc["systems"]["ports"][self.game]["strategy"])
            self.assertIsNone(self.nav.native_admitted)

    def _deferred_fixture(self, root, client):
        from gaming_session import Session
        from native_library import bind_catalog
        from native_runtime import RECEIPT
        ordinary, _ = self.g8c_view()
        client.direct_content = True
        client.preparation = ("REMOTE_READ",)
        self.nav.native_binding = bind_catalog(self.nav, self.catalog)
        self.nav.authenticated_native = self.catalog
        (root / "platform.txt").write_text("Amlogic-ng.arm")
        (root / RECEIPT).parent.mkdir()
        (root / RECEIPT).write_text("{}")
        platform = SimpleNamespace(root=root, native_session=None, download_pilot=None)
        return Session(client, ordinary, self.journal(), navigation=self.nav, engine_records={}), platform

    def test_r32_deferred_local_route_without_cloud_grant(self):
        from hashlib import sha256
        from library import combine
        from native_library import unify
        from dispatcher import select, key_for
        client = self.client([])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session, platform = self._deferred_fixture(root, client)
            self.assertTrue(session.stage_native(platform))
            self.assertIsNone(self.nav.native_admitted)
            client.call.assert_not_called()
            self.assertEqual(self.nav.native_pending, self.game)
            token = sha256(self.selection.identity.encode()).hexdigest()
            document, _ = self.nav.document(root, can_resolve=True, remote=True,
                                             allowed=set(session.tokens), pinned=session.pinned)
            row = document["systems"]["ports"][self.game]
            self.assertEqual(row["status"], "Se comprobará al iniciar")
            view = SimpleNamespace(library=LIBRARY, directory=root,
                systems={k: {"games": v} for k, v in document["systems"].items()})
            entry = select(unify(combine((), cloud=view)), token, mixed=True)
            self.assertEqual(key_for(entry), token)
            local = Mock(variant=VARIANT, usb_source=None)
            local.play.return_value = True
            platform.native_session = local
            self.assertTrue(session.play(platform, *session.tokens[token]))
            local.play.assert_called_once()
            client.call.assert_not_called()

    def test_r32_deferred_remote_grant_at_selection_once(self):
        _, reply = self.g8c_view()
        reply["extensions"] = nm.extensions(nm.SQUASHFS)
        caps = dict(self.caps(), extensions=nm.extensions(nm.SQUASHFS), native_limits=nm.SQ_LIMITS)
        client = self.client([caps, reply])
        with tempfile.TemporaryDirectory() as tmp:
            session, platform = self._deferred_fixture(Path(tmp), client)
            self.assertTrue(session.stage_native(platform))
            candidate = Mock(variant=VARIANT)
            candidate.play_candidate.return_value = True
            with patch.object(native_session.CloudNativeSession, "discover_candidate", return_value=candidate) as discover, \
                 patch.object(native_session.NativeSession, "discover", return_value=None):
                self.assertTrue(session.play(platform, "ports", self.game))
                discover.assert_called_once()
                self.assertEqual(discover.call_args.args[3].transport, nm.SQUASHFS)
            self.assertEqual(client.call.call_count, 2)
            self.assertEqual(self.nav.native_admitted, self.game)
            self.assertIsNone(self.nav.native_pending)
            candidate.play_candidate.assert_called_once()

    def test_r32_deferred_denial_leaves_no_reservation(self):
        client = self.client([dict(version=VERSION, result="BLOCKED",
                                   reason="NATIVE_CAPABILITY_UNAVAILABLE")])
        with tempfile.TemporaryDirectory() as tmp:
            session, platform = self._deferred_fixture(Path(tmp), client)
            self.assertTrue(session.stage_native(platform))
            with patch.object(native_session.CloudNativeSession, "discover_candidate") as discover:
                self.assertFalse(session.play(platform, "ports", self.game))
                discover.assert_not_called()
            self.assertIsNone(self.nav.native_admitted)
            self.assertIsNone(session.journal.state["mixed_reservation"])
            self.assertEqual(client.call.call_count, 1)

    def test_r32_deferred_cancel_before_grant(self):
        client = self.client([])
        with tempfile.TemporaryDirectory() as tmp:
            session, platform = self._deferred_fixture(Path(tmp), client)
            self.assertTrue(session.stage_native(platform))
            self.assertFalse(session.play(platform, "ports", self.game, cancelled=lambda: True))
            client.call.assert_not_called()

    def test_g10_async_cancel_waits_for_exact_terminal(self):
        j = self.journal()
        client = self.client([self.caps(),self.reply("PREPARING"),
                              self.reply("BLOCKED",reason="NATIVE_RECOVERY_PENDING"),
                              self.reply("CANCELLED")])
        r = nm.Reservation(client,j,self.selection)
        self.assertEqual(r.prepare(),"PREPARING")
        with patch("gaming_session.exited"),patch("gaming_session.clear_handoff"), \
             patch.object(nm,"absent"),patch.object(nm.time,"sleep"):
            r.retire(Mock(),operation="cancel")
        self.assertEqual(r.phase,"RETIRED")
        self.assertIsNone(j.state["mixed_reservation"])
        self.assertEqual([x.args[0] for x in client.call.call_args_list],
                         ["capabilities","prepare","cancel","cancel"])

    def test_exact_signed_selection_and_local_target(self):
        self.assertEqual(self.selection.identity,native_identity(GALAXY_ID,VARIANT))
        self.assertEqual(self.selection.game,self.game)
        self.assertEqual(self.game,"gc-ad2a618c077dfc0c78e4b189167d1b50")
        self.assertEqual(self.selection.identity,"np-ef033478f04ee2656decc40cd2d52a50")
        self.assertNotEqual(self.selection.game,self.selection.identity)
        self.assertEqual(nm.validate_fields(self.selection.fields),self.selection.fields)
        for target in ("Amlogic-ne.aarch64","unknown"):
            with self.assertRaises(ProtocolError):
                nm.Selection.bind(self.catalog,self.nav,self.pinned,target,10)
        with self.assertRaises(ProtocolError):
            nm.Selection.bind(self.catalog,self.nav,self.pinned,"Amlogic-ng.arm",1001)
        self.nav.games[self.game]["resource_revision"]="f"*64
        with self.assertRaises(ProtocolError):
            nm.Selection.bind(self.catalog,self.nav,self.pinned,"Amlogic-ng.arm",10)
        # Existing production ROM selector still explicitly refuses ports.
        with self.assertRaises(ProtocolError):
            self.pinned.selection("ports",self.game,10)
        self.assertIsNone(native_session.CloudNativeSession.discover_candidate(
            None,None,None,self.selection,admission_guard=lambda: False))

    def test_no_grant_and_malformed_grant(self):
        for response in (dict(result="BLOCKED"),dict(result="OK",extensions=[])):
            j=self.journal()
            client=self.client([response])
            with self.assertRaises(ProtocolError):
                nm.Reservation(client,j,self.selection).prepare()
            j.write.assert_not_called()
            self.assertEqual(client.call.call_count,1)
        malformed=self.caps()
        malformed["native_limits"]["readonly"]=1
        with self.assertRaises(ProtocolError):
            nm.negotiate(self.client([malformed]))

    def test_mount_receipt_source_flags_submount_alias_and_exact_root(self):
        offer=nm.Offer.validate(self.projection(),self.selection)
        self.assertEqual(offer.verify_mount(nm.parse_mounts(self.mountinfo())).mount_id,42)
        for raw in (self.mountinfo(flags="ro,nosuid,nodev"),self.mountinfo(fs="ext4"),
                    self.mountinfo(source="foreign"),self.mountinfo().replace("42 1","43 1"),
                    self.mountinfo()+f"43 42 0:43 / {nm.projection_path(self.selection.reservation)}/gamedata ro - ext4 test ro\n",
                    self.mountinfo()+f"43 1 0:42 / /foreign ro - fuse {nm.projection_source(self.selection.reservation)} ro\n"):
            with self.subTest(raw=raw),self.assertRaises(ProtocolError):
                offer.verify_mount(nm.parse_mounts(raw))
        for change in (dict(root="/storage/.mnt/cloud"),dict(nodev=False),dict(mount_id=True),
                       dict(manifest_digest="a"*64),dict(noexec=1)):
            with self.assertRaises(ProtocolError):
                nm.Offer.validate(dict(self.projection(),**change),self.selection)

    def test_pin_only_directories_and_detect_replacement(self):
        offer=nm.Offer.validate(self.projection(),self.selection)
        rows=nm.parse_mounts(self.mountinfo())
        reader=Mock(return_value=rows)
        info=SimpleNamespace(st_mode=stat.S_IFDIR|0o555,st_uid=0)
        private=SimpleNamespace(st_mode=stat.S_IFDIR|0o700,st_uid=0)
        with patch.object(nm.os,"open",side_effect=[11,12,13,14]) as op, \
             patch.object(nm.os,"fstat",side_effect=lambda fd: private if fd==11 else info), \
             patch.object(nm.os,"close") as closed, \
             patch.object(nm,"descriptor_mount",return_value=42):
            with nm.pin(offer,("gamedata","embedded"),reader=reader) as (paths,check):
                self.assertEqual(set(paths),{"gamedata","embedded"})
                self.assertEqual([x.args[0] for x in op.call_args_list],
                                 [nm.ROOT,nm.projection_path(self.selection.reservation).name,"gamedata","embedded"])
                self.assertTrue(all(x.args[1] & os.O_PATH for x in op.call_args_list))
                reader.return_value=nm.parse_mounts(self.mountinfo().replace("42 1","43 1"))
                with self.assertRaises(ProtocolError):
                    check()
            self.assertEqual(closed.call_count,4)

    def test_reserve_prepare_attach_release_order_and_existing_journal(self):
        client=self.client([self.caps(),self.reply("PREPARING"),self.active("PREPARED"),
                            self.active("OFFERED",native_projection=self.projection()),
                            self.active("RUNNING",native_projection=self.projection()),self.reply("RELEASED")])
        j=self.journal()
        r=nm.Reservation(client,j,self.selection)
        self.assertEqual(r.prepare(),"PREPARING")
        self.assertEqual(j.state["mixed_native"],self.selection.fields)
        self.assertEqual(r.poll_preparation(),"PREPARED")
        offer=r.handoff()
        self.assertEqual(offer.mount_id,42)
        revalidate=Mock()
        r.attach(revalidate)
        self.assertEqual(revalidate.call_count,2)
        platform=Mock()
        platform.unit_status.return_value=("inactive","0")
        with patch.object(nm,"absent") as absent,patch("gaming_session.clear_handoff") as clear:
            r.retire(platform,operation="release")
        absent.assert_called_once_with(self.selection.reservation)
        clear.assert_called_once_with(self.selection.reservation,historical=True)
        self.assertIsNone(j.state["mixed_native"])
        self.assertEqual([x.args[0] for x in client.call.call_args_list],
                         ["capabilities","prepare","status","handoff","attach","release"])

    def test_running_status_fault_retains_journal(self):
        client=self.client([self.caps(),self.active("PREPARED"),
                            self.active("OFFERED",native_projection=self.projection()),
                            self.active("RUNNING",native_projection=self.projection()),
                            self.active("RUNNING",native_projection=dict(self.projection(),mount_id=43))])
        j=self.journal()
        r=nm.Reservation(client,j,self.selection)
        r.prepare()
        r.handoff()
        r.attach(lambda:None)
        with self.assertRaises(ProtocolError):
            r.check_running()
        self.assertEqual(j.state["mixed_native"],self.selection.fields)

    def test_lost_prepare_and_unknown_recovery_preserve_reservation(self):
        j=self.journal()
        client=self.client([self.caps(),OSError("lost response")])
        with self.assertRaises(OSError):
            nm.Reservation(client,j,self.selection).prepare()
        self.assertEqual(j.state["mixed_reservation"],self.selection.reservation)
        platform=Mock()
        platform.unit_status.return_value=("inactive","0")
        client=self.client([dict(result="BLOCKED",reason="RESERVATION_UNKNOWN")])
        with self.assertRaises(ProtocolError):
            nm.recover(client,j,platform)
        self.assertEqual(j.state["mixed_native"],self.selection.fields)
        client=self.client([self.reply("RELEASED")])
        with patch.object(nm,"absent",side_effect=ProtocolError("mounted")):
            with self.assertRaises(ProtocolError):
                nm.recover(client,j,platform)
        self.assertEqual(j.state["mixed_native"],self.selection.fields)
        client=self.client([self.reply("RELEASED")])
        with patch.object(nm,"absent"),patch("gaming_session.clear_handoff"):
            nm.recover(client,j,platform)
        self.assertIsNone(j.state["mixed_native"])

    def test_worker_gate_denies_wrong_pid_and_does_not_send_R_before_attach(self):
        peer=MagicMock()
        peer.getsockopt.return_value=struct.pack("3i",123,1000,1000)
        peer.recv.return_value=b"V"
        listener=Mock()
        listener.accept.return_value=(peer,None)
        platform=Mock()
        platform.unit_status.return_value=("active","123")
        platform.cgroup_pids.return_value=[999]
        authorize=Mock()
        with self.assertRaises(ProtocolError):
            accept_attachment(platform,listener,authorize)
        authorize.assert_not_called()
        peer.sendall.assert_not_called()
        platform.cgroup_pids.return_value=[123]
        authorize.side_effect=ProtocolError("attach rejected")
        with self.assertRaises(ProtocolError):
            accept_attachment(platform,listener,authorize)
        peer.sendall.assert_not_called()
        authorize.side_effect=None
        accept_attachment(platform,listener,authorize)
        peer.sendall.assert_called_once_with(b"R")

    def test_source_candidate_orchestration_and_dormant_gate(self):
        client=self.client([self.caps(),self.active("PREPARED"),
                            self.active("OFFERED",native_projection=self.projection()),
                            self.active("RUNNING",native_projection=self.projection()),self.reply("RELEASED")])
        j=self.journal()
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            launcher=root/native_session.LAUNCHER
            launcher.parent.mkdir(parents=True)
            launcher.write_bytes(b"fixture R26_N23_NATIVE_ATTACH_V1 R26_N23_INTERNAL_STATE_V1")
            snapshot={root/native_session.ENGINE:None}
            tree=Mock(root=root)

            @contextmanager
            def opened():
                fd=os.open(root,os.O_RDONLY | os.O_DIRECTORY)
                try:
                    yield fd,snapshot
                finally:
                    os.close(fd)

            tree.open.side_effect=opened
            platform=Mock(root=root)
            platform.kodi_state.return_value="stopped"
            platform.unit_status.side_effect=lambda unit: ("active","456") if unit == native_session.FRONTEND else ("inactive","0")
            platform.property.return_value="success"
            guard=Mock(return_value=True)
            candidate=native_session.CloudNativeSession(client,j,self.selection,(tree,snapshot),admission_guard=guard)
            self.assertFalse(candidate.play_candidate(platform))
            client.call.assert_not_called()
            lane=root/"lane"
            lane.mkdir()
            revalidate=Mock()

            @contextmanager
            def projection(*args):
                yield lane,["fixture bind"],revalidate

            @contextmanager
            def listener():
                yield Mock()

            gate=lambda platform,listener,authorize:authorize()
            with patch.object(candidate,"enabled",True), \
                 patch.object(native_session,"cloud_projection",side_effect=projection), \
                 patch.object(native_session.socket,"socket",side_effect=lambda *_:listener()), \
                 patch.object(Path,"chmod"), \
                 patch.object(candidate,"start_native",return_value=None) as start, \
                 patch.object(native_session,"frontend_identity",return_value=(1000,1000)), \
                 patch("gaming_session.accept_attachment",side_effect=gate), \
                 patch.object(nm,"absent"),patch("gaming_session.clear_handoff"):
                self.assertTrue(candidate.play_candidate(platform))
            start.assert_called_once_with(platform,lane,["fixture bind"],cloud_variant=VARIANT)
            self.assertIsNone(j.state["mixed_reservation"])
            self.assertEqual([x.args[0] for x in client.call.call_args_list],
                             ["capabilities","prepare","handoff","attach","release"])

    def test_cloud_projection_uses_same_internal_variant_as_local(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            @contextmanager
            def pin(*args):
                yield {"gamedata": root/"gamedata", "embedded": root/"embedded"}, Mock()
            with patch.object(native_session, "RUN_ROOT", root), \
                 patch.object(native_session, "ram_lane"), \
                 patch.object(native_session, "galaxy_audio_profile"), \
                 patch.object(native_session, "stage_packaged_engine"), \
                 patch.object(native_session, "read_mounts", return_value=[]), \
                 patch.object(nm, "pin", side_effect=pin):
                with native_session.cloud_projection(None, self.selection, (None, None), Mock()) as (lane, _, _):
                    self.assertFalse((lane/"state").exists())
                    for name in native_session.STATE_ROOTS:
                        self.assertEqual((lane/name).readlink(), native_session.DATA / VARIANT / name)

    def test_cloud_unit_uses_internal_noexec_and_no_usb(self):
        session = native_session.NativeSession((None, None), (None, None), VARIANT)
        platform = Mock(root=Path("/fixture"))
        platform.runtime_options.return_value = ["--property=InaccessiblePaths=-/storage/.mnt",
                                                  "--property=ReadWritePaths=/run/masqelec-retro-runtime"]
        lane = Path("/run/masqelec-native-1234567890abcdef")
        session.start_native(platform, lane, [], cloud_variant=VARIANT)
        args = platform.call.call_args.args
        self.assertIn(f"--property=NoExecPaths={lane}/gamedata {lane}/embedded {native_session.DATA.parents[1]}", args)
        self.assertIn("--property=ReadWritePaths=/run/masqelec-retro-runtime", args)
        self.assertEqual(args[-3:], (str(lane), "cloud", VARIANT))

    def test_priority_and_separate_variants_without_mutating_owner(self):
        rows=[(GALAXY_ID,VARIANT,"CLOUD","gc"),(GALAXY_ID,VARIANT,"LOCAL","local"),
              (GALAXY_ID,VARIANT,"USB","usb-owner"),(GALAXY_ID,"RMGP01-r0-s1","CLOUD","other")]
        key=self.selection.identity
        self.assertEqual(nm.preferred(rows)[key],("USB","usb-owner"))
        self.assertEqual(len(nm.preferred(rows)),2)
        self.assertEqual(nm.preferred([rows[0],rows[3]])[key],("CLOUD","gc"))
        with self.assertRaises(ProtocolError):
            nm.preferred(rows+[rows[2]])


    def squash_fixture(self):
        from dataclasses import replace
        self.selection = replace(self.selection, transport=nm.SQUASHFS)
        progress = dict(phase="PRELOADING", bytes_verified=8, bytes_total=64,
                        bytes_required=16, background_rate=0)
        projection = dict(root=str(nm.projection_path(self.selection.reservation, nm.SQUASHFS)),
                          mount_id=42, device="253:1", source="/dev/dm-1", integrity="DM_VERITY",
                          readonly=True, noexec=True, nosuid=True, nodev=True)
        def reply(result, **extra):
            data = self.active(result) if result in {"PREPARED", "OFFERED", "RUNNING"} else self.reply(result)
            data["extensions"] = nm.extensions(nm.SQUASHFS)
            if result in {"PREPARING", "PREPARED", "OFFERED", "RUNNING"}:
                data["progress"] = dict(progress, bytes_verified=8 if result == "PREPARING" else 16)
            if result in {"OFFERED", "RUNNING"}:
                data["native_projection"] = projection
            return dict(data, **extra)
        return reply, projection

    def test_r33_exact_grant_no_silent_downgrade(self):
        caps = dict(self.caps(), extensions=nm.extensions(nm.SQUASHFS), native_limits=nm.SQ_LIMITS)
        self.assertTrue(nm.negotiate(self.client([caps]), nm.SQUASHFS))
        self.assertFalse(nm.negotiate(self.client([self.caps()]), nm.SQUASHFS))
        caps["native_limits"] = dict(nm.SQ_LIMITS, integrity=["FILE_SHA256"])
        with self.assertRaises(ProtocolError):
            nm.negotiate(self.client([caps]), nm.SQUASHFS)

    def test_r33_prepare_progress_attach_release_without_full_image(self):
        reply, _ = self.squash_fixture()
        client = self.client([reply("PREPARING"), reply("PREPARED"), reply("OFFERED"),
                              reply("RUNNING"), reply("RUNNING"), reply("RELEASED")])
        j = self.journal()
        r = nm.Reservation(client, j, self.selection)
        self.assertEqual(r.prepare(), "PREPARING")
        self.assertEqual(j.state["mixed_native_transport"], nm.SQUASHFS)
        self.assertEqual(r.progress["bytes_verified"], 8)
        self.assertEqual(r.poll_preparation(), "PREPARED")
        self.assertLess(r.progress["bytes_verified"], r.progress["bytes_total"])
        self.assertEqual(r.handoff().transport, nm.SQUASHFS)
        r.attach(Mock())
        r.check_running()
        with patch("gaming_session.exited"), patch.object(nm, "absent") as absent, patch("gaming_session.clear_handoff"):
            r.retire(Mock(), operation="release")
        absent.assert_called_once_with(self.selection.reservation, transport=nm.SQUASHFS)
        self.assertIsNone(j.state["mixed_native_transport"])
        for call in client.call.call_args_list:
            self.assertEqual(call.kwargs, dict(extensions=nm.extensions(nm.SQUASHFS), **self.selection.fields))

    def test_r33_lost_prepare_reply_uses_exact_status(self):
        reply, _ = self.squash_fixture()
        client = self.client([ProtocolError("lost",code="DISPATCH_UNCERTAIN"), reply("PREPARING")])
        j = self.journal()
        r = nm.Reservation(client, j, self.selection)
        self.assertEqual(r.prepare(), "PREPARING")
        self.assertEqual([x.args[0] for x in client.call.call_args_list], ["prepare", "status"])
        self.assertEqual(client.call.call_args_list[0].kwargs, client.call.call_args_list[1].kwargs)

    def test_r33_usb_required_and_cancel_before_attach(self):
        reply, _ = self.squash_fixture()
        for ready in (False, True):
            with self.subTest(ready=ready):
                responses = ([reply("PREPARED"), reply("OFFERED"), reply("CANCELLED")]
                             if ready else [reply("CANCELLED", reason="USB_REQUIRED"),
                                            reply("CANCELLED", reason="USB_REQUIRED")])
                client = self.client(responses)
                j = self.journal()
                r = nm.Reservation(client, j, self.selection)
                r.prepare()
                if ready:
                    r.handoff()
                else:
                    self.assertEqual(r.reason, "USB_REQUIRED")
                with patch("gaming_session.exited"), patch.object(nm,"absent"), patch("gaming_session.clear_handoff"):
                    r.retire(Mock(), operation="cancel")
                self.assertIsNone(j.state["mixed_reservation"])
                self.assertEqual(client.call.call_args.args[0], "cancel")

    def test_r33_mount_proof_alias_and_rw_superblock(self):
        _, projection = self.squash_fixture()
        offer = nm.Offer.validate(projection, self.selection)
        path = projection["root"]
        row = f"42 1 253:1 / {path} ro,nosuid,nodev,noexec - squashfs /dev/dm-1 ro"
        raw = "1 0 0:1 / / rw - ext4 root rw\n" + row
        self.assertEqual(offer.verify_mount(nm.parse_mounts(raw)).fs, "squashfs")
        for bad in (raw[:-2]+"rw", raw.replace("253:1", "253:2"),
                    raw+"\n43 1 253:1 / /other ro - squashfs /dev/dm-1 ro",
                    raw+"\n43 42 0:5 / "+path+"/embedded ro - tmpfs tmpfs ro",
                    raw.replace("noexec", "exec")):
            with self.assertRaises(ProtocolError):
                offer.verify_mount(nm.parse_mounts(bad))

    def test_r33_recovery_does_not_downgrade(self):
        reply, _ = self.squash_fixture()
        client = self.client([reply("RELEASED")])
        j = self.journal()
        j.state.update(mixed_reservation=self.selection.reservation,
                       mixed_native=self.selection.fields, mixed_native_transport=nm.SQUASHFS)
        with patch("gaming_session.exited"), patch.object(nm,"absent"), patch("gaming_session.clear_handoff"):
            nm.recover(client, j, Mock())
        client.call.assert_called_once_with("reconcile", extensions=nm.extensions(nm.SQUASHFS),
                                            **self.selection.fields)
        self.assertIsNone(j.state["mixed_native_transport"])

    def test_r33_play_candidate_progressive_and_usb_required(self):
        reply, _ = self.squash_fixture()
        for usb_required in (False, True):
            with self.subTest(usb_required=usb_required), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                lane = root/"lane"
                lane.mkdir()
                responses = ([reply("PREPARING"), reply("CANCELLED", reason="USB_REQUIRED"),
                              reply("CANCELLED", reason="USB_REQUIRED")] if usb_required else
                             [reply("PREPARING"), reply("PREPARED"), reply("OFFERED"),
                              reply("RUNNING"), reply("RELEASED")])
                client = self.client(responses)
                j = self.journal()
                platform = Mock(root=root)
                platform.kodi_state.return_value = "stopped"
                platform.unit_status.side_effect = lambda unit: ("active","456") if unit == native_session.FRONTEND else ("inactive","0")
                platform.property.return_value = "success"
                candidate = native_session.CloudNativeSession(client, j, self.selection, (Mock(root=root), {}),
                                     admission_guard=lambda: True, enabled=True)
                @contextmanager
                def projection(*args):
                    yield lane, ["fixture bind"], Mock()
                @contextmanager
                def listener():
                    yield Mock()
                report = Mock()
                with patch.object(candidate,"verify_launcher"), patch.object(candidate,"start_native",return_value=Mock(**{"wait.return_value":0})) as start, \
                     patch.object(native_session,"cloud_projection",side_effect=projection), \
                     patch.object(native_session.socket,"socket",side_effect=lambda *_:listener()), \
                     patch.object(Path,"chmod"), patch.object(native_session.time,"sleep"), \
                     patch("gaming_session.accept_attachment",side_effect=lambda p,l,a:a()), \
                     patch.object(nm,"absent"), patch("gaming_session.clear_handoff"):
                    self.assertEqual(candidate.play_candidate(platform,report=report), not usb_required)
                self.assertEqual(report.call_args_list[0].args[0], "VALIDATING")
                self.assertTrue(any(c.args[0]=="SQUASHFS_PREPARING" for c in report.call_args_list))
                if usb_required:
                    start.assert_not_called()
                    report.assert_called_with("USB_REQUIRED")
                else:
                    start.assert_called_once_with(platform,lane,["fixture bind"],cloud_variant=VARIANT,
                                                  squashfs_reservation=self.selection.reservation)
                self.assertIsNone(j.state["mixed_reservation"])

    def test_r33_fix1_exit_race_and_failure_fences(self):
        reply, _ = self.squash_fixture()
        cases = (
            ("GAME_INSTANCE_UNVERIFIED", True, 0, False, False, True),
            ("GAME_EXIT_UNVERIFIED", True, 0, False, False, True),
            ("GAME_INSTANCE_UNVERIFIED", True, 1, False, False, False),
            ("GAME_INSTANCE_UNVERIFIED", False, 0, False, False, False),
            ("GAME_INSTANCE_UNVERIFIED", True, 0, True, False, False),
            ("NATIVE_PROJECTION_UNVERIFIED", True, 0, False, False, False),
            ("GAME_INSTANCE_UNVERIFIED", True, 0, False, True, False),
            ("GAME_INSTANCE_UNVERIFIED", True, None, False, False, False),
        )
        for reason, ended, status, wrong_identity, bad_release, expected in cases:
            with self.subTest(reason=reason, ended=ended, status=status,
                              wrong_identity=wrong_identity, bad_release=bad_release):
                with tempfile.TemporaryDirectory() as work:
                    root = Path(work)
                    lane = root/"lane"
                    lane.mkdir()
                    blocked = reply("BLOCKED", reason=reason)
                    if wrong_identity:
                        blocked["reservation"] = str(uuid4())
                    release = reply("BLOCKED", reason="NATIVE_RECOVERY_PENDING") if bad_release else reply("RELEASED")
                    client = self.client([reply("PREPARED"), reply("OFFERED"), reply("RUNNING"), blocked, release])
                    j = self.journal()
                    platform = Mock(root=root)
                    platform.kodi_state.return_value = "stopped"
                    active = [True]
                    def unit_status(unit):
                        return ("active","456") if unit == native_session.FRONTEND or active[0] else ("inactive","0")
                    platform.unit_status.side_effect = unit_status
                    platform.call.side_effect = lambda *a, **k: active.__setitem__(0, False)
                    def status_reply(operation, **fields):
                        if operation == "status" and ended:
                            active[0] = False
                        return next(responses)
                    responses = iter(client.call.side_effect)
                    client.call.side_effect = status_reply
                    waiter = Mock(**{"wait.return_value": status})
                    if status is None:
                        waiter.wait.side_effect = subprocess.TimeoutExpired("systemd-run", 5)
                    candidate = native_session.CloudNativeSession(client, j, self.selection, (Mock(root=root), {}),
                                             admission_guard=lambda: True, enabled=True)
                    revalidate = Mock()
                    @contextmanager
                    def projection(*args):
                        yield lane, ["fixture bind"], revalidate
                    @contextmanager
                    def listener():
                        yield Mock()
                    report = Mock()
                    with patch.object(candidate,"verify_launcher"), patch.object(candidate,"start_native",return_value=waiter), \
                         patch.object(native_session,"cloud_projection",side_effect=projection), \
                         patch.object(native_session.socket,"socket",side_effect=lambda *_:listener()), \
                         patch.object(Path,"chmod"), patch.object(native_session.time,"sleep"), \
                         patch("gaming_session.accept_attachment",side_effect=lambda p,l,a:a()), \
                         patch.object(nm,"absent"), patch("gaming_session.clear_handoff"):
                        if bad_release or status is None:
                            with self.assertRaises(ProtocolError) as error:
                                candidate.play_candidate(platform,report=report)
                            self.assertEqual(error.exception.code, "NATIVE_RECOVERY_PENDING")
                            self.assertEqual(j.state["mixed_reservation"], self.selection.reservation)
                            report.assert_called_with("RECOVERY_FAILED")
                        else:
                            self.assertEqual(candidate.play_candidate(platform,report=report), expected)
                            self.assertIsNone(j.state["mixed_reservation"])
                            report.assert_called_with("RESTORING_CATALOG" if expected else "EXECUTION_FAILED")
                    self.assertEqual([x.args[0] for x in client.call.call_args_list],
                                     ["prepare","handoff","attach","status"] + ([] if status is None else ["release"]))
                    if expected:
                        platform.call.assert_not_called()
                    if not ended:
                        self.assertEqual(platform.call.call_args.args[:2], ("systemctl","stop"))

    def test_r33_fix1_busy_keeps_local_proof_and_cadence(self):
        reply, _ = self.squash_fixture()
        client = self.client([reply("PREPARED"), reply("OFFERED"), reply("RUNNING"),
                              reply("BLOCKED", reason="BUSY")])
        r = nm.Reservation(client, self.journal(), self.selection)
        r.prepare(); r.handoff(); r.attach(Mock())
        session = native_session.CloudNativeSession(client, r.journal, self.selection, (None, None),
                                                    admission_guard=lambda: True, enabled=True)
        session.reservation = r
        guard = Mock()
        waiter = Mock(**{"wait.return_value":0})
        with patch.object(native_session, "game_running", side_effect=[True,False]), \
             patch.object(session,"check_preparing"), patch.object(native_session,"exited"), \
             patch.object(native_session.time,"sleep") as sleep:
            self.assertTrue(session.watch_running(Mock(),guard,lambda:False,waiter))
        guard.assert_called_once()
        sleep.assert_called_once_with(1)
        self.assertEqual(r.busy_status,1)

    def test_r33_fix1_status_during_deactivation_waits_for_terminal_receipt(self):
        reply, _ = self.squash_fixture()
        client = self.client([reply("PREPARED"), reply("OFFERED"), reply("RUNNING"),
                              reply("BLOCKED", reason="GAME_EXIT_UNVERIFIED")])
        r = nm.Reservation(client, self.journal(), self.selection)
        r.prepare(); r.handoff(); r.attach(Mock())
        session = native_session.CloudNativeSession(client, r.journal, self.selection, (None, None),
                                                    admission_guard=lambda: True, enabled=True)
        session.reservation = r
        platform = Mock()
        platform.unit_status.return_value = ("deactivating","0")
        waiter = Mock(**{"wait.return_value":0})
        with patch.object(native_session,"game_running",side_effect=[True,True,False]), \
             patch.object(session,"check_preparing"), patch.object(native_session,"exited"), \
             patch.object(native_session.time,"sleep") as sleep:
            self.assertTrue(session.watch_running(platform,Mock(),lambda:False,waiter))
        self.assertEqual([x.kwargs for x in waiter.wait.call_args_list],[{"timeout":1},{"timeout":5}])
        sleep.assert_not_called()

    def _adaptive_fixture(self, statuses, *, end=21, lease=120, pending=False):
        from concurrent.futures import Future
        reply, _ = self.squash_fixture()
        now = [10.]
        calls, local, stops = [], [], []
        client = self.client([])
        client.clock.side_effect = lambda: now[0]
        def call(operation, **fields):
            if operation == "status":
                self.assertEqual(fields, dict(single_status=True, extensions=nm.extensions(nm.SQUASHFS),
                                              **self.selection.fields))
                calls.append(now[0])
                value = statuses.pop(0) if statuses else "BUSY"
                if isinstance(value, Exception):
                    raise value
                if value == "BUSY":
                    return reply("BLOCKED", reason="BUSY")
                if value == "RACE":
                    return reply("BLOCKED", reason="GAME_EXIT_UNVERIFIED")
                if value == "BAD":
                    return reply("RUNNING", expires_at=now[0]+120, game="wrong")
                if value == "COMPLETE":
                    return reply("RUNNING", expires_at=now[0]+120,
                                 progress=dict(phase="COMPLETE", bytes_total=64, bytes_required=16,
                                               bytes_verified=64, background_rate=0))
                return reply("RUNNING", expires_at=now[0]+120)
            return reply(dict(prepare="PREPARED", handoff="OFFERED", attach="RUNNING")[operation],
                         expires_at=now[0]+lease)
        client.call.side_effect = call
        session = native_session.CloudNativeSession(client, self.journal(), self.selection, (None, None),
                         admission_guard=lambda: True, enabled=True, adaptive_poll=True)
        r = session.reservation
        r.prepare(); r.handoff(); r.attach(Mock())
        class Worker:
            def __init__(self, **_): pass
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, fn):
                f = Future()
                if pending:
                    # A blocked transport must not prevent a local check or stop.
                    class Delayed:
                        def done(self): return False
                        def result(self): return fn()
                    return Delayed()
                try: f.set_result(fn())
                except Exception as error: f.set_exception(error)
                return f
        def running(*_):
            local.append(now[0])
            return now[0] < end
        def stop(*_):
            stops.append(now[0])
        def advance(seconds):
            self.assertGreater(seconds, 0)
            now[0] += seconds
        with patch.object(native_session, "ThreadPoolExecutor", Worker), \
             patch.object(native_session, "game_running", side_effect=running), \
             patch.object(native_session, "stop_game", side_effect=stop), \
             patch.object(session, "check_preparing"), patch.object(native_session, "exited"), \
             patch.object(native_session.time, "sleep", side_effect=advance):
            error = None
            try:
                result = session.watch_running(Mock(), Mock(), lambda: False, Mock(**{"wait.return_value":0}))
                self.assertTrue(result)
            except ProtocolError as exc:
                error = exc
        return calls, local, stops, error, now[0], r

    def test_r33_fix2_five_then_ten_and_no_poll_on_exit(self):
        calls, local, stops, error, end, r = self._adaptive_fixture(["COMPLETE", "INCOMPLETE"], end=29)
        self.assertEqual(calls, [15, 26])
        self.assertEqual(local, list(range(10,30)))
        self.assertEqual(stops, [])
        self.assertIsNone(error)
        self.assertEqual(r.running_interval(), 5)

    def test_r33_fix2_transient_retries_preserve_identity_and_lease(self):
        calls, _, stops, error, _, r = self._adaptive_fixture(
            [ProtocolError("lost", code="DISPATCH_UNCERTAIN"), "BUSY", "COMPLETE"], end=24)
        self.assertEqual(calls, [15,17,19])
        self.assertEqual(stops, [])
        self.assertIsNone(error)
        self.assertEqual(r.running_confirmed_at, 20)

    def test_r33_fix2_uncertainty_never_outlives_lease_or_thirty_seconds(self):
        for lease, expected in ((120,40),(9,19)):
            with self.subTest(lease=lease):
                calls, _, stops, error, _, r = self._adaptive_fixture([], end=60, lease=lease)
                self.assertEqual(stops,[expected])
                self.assertEqual(error.code,"NATIVE_RECOVERY_PENDING")
                self.assertEqual(r.running_confirmed_at,10)
                self.assertTrue(all(c < expected for c in calls))

    def test_r33_fix2_stalled_status_local_exit_and_deadline(self):
        calls, local, stops, error, _, _ = self._adaptive_fixture(["RACE"], end=18, pending=True)
        self.assertEqual(local[:9], list(range(10,19)))
        self.assertEqual(calls,[18])
        self.assertEqual(stops,[])
        self.assertIsNone(error)
        _, local, stops, error, _, _ = self._adaptive_fixture([], end=60, lease=9, pending=True)
        self.assertEqual(local,list(range(10,20)))
        self.assertEqual(stops,[19])
        self.assertEqual(error.code,"NATIVE_RECOVERY_PENDING")

    def test_r33_fix2_real_worker_does_not_block_local_guard(self):
        from threading import Event
        reply, _ = self.squash_fixture()
        client = self.client([])
        now = [10.]
        client.clock.side_effect = lambda: now[0]
        started, allow_reply, finished = Event(), Event(), Event()
        status_calls = []
        def call(operation, **fields):
            if operation == "status":
                status_calls.append(fields)
                started.set()
                if not allow_reply.wait(2):
                    raise AssertionError("Local guard blocked by status")
                finished.set()
                return reply("BLOCKED", reason="GAME_EXIT_UNVERIFIED")
            return reply(dict(prepare="PREPARED", handoff="OFFERED", attach="RUNNING")[operation],
                         expires_at=130)
        client.call.side_effect = call
        session = native_session.CloudNativeSession(client, self.journal(),self.selection,(None,None),
                           admission_guard=lambda:True,enabled=True,adaptive_poll=True)
        r = session.reservation
        r.prepare(); r.handoff(); r.attach(Mock())
        def advance(seconds):
            if now[0] == 15:
                self.assertTrue(started.wait(2))
                self.assertFalse(finished.is_set())
            now[0] += seconds
        def running(*_):
            if now[0] >= 17:
                self.assertTrue(started.is_set())
                allow_reply.set()
                return False
            if now[0] == 16:
                self.assertFalse(finished.is_set())
            return True
        with patch.object(native_session.time,"sleep",side_effect=advance), \
             patch.object(native_session,"game_running",side_effect=running), \
             patch.object(session,"check_preparing"),patch.object(native_session,"exited"), \
             patch.object(native_session,"stop_game") as stop:
            self.assertTrue(session.watch_running(Mock(),Mock(),lambda:False,Mock(**{"wait.return_value":0})))
            self.assertTrue(finished.is_set())
            stop.assert_not_called()
        self.assertEqual(len(status_calls),1)

    def test_r33_fix2_invalid_identity_is_not_transient(self):
        calls, _, stops, error, _, _ = self._adaptive_fixture(["BAD"], end=40)
        self.assertEqual(calls,[15])
        self.assertEqual(stops,[16])
        self.assertEqual(error.code,"NATIVE_RESERVATION_UNVERIFIED")

    def test_r33_fix2_complete_is_not_zero_rate_or_partial(self):
        reply, _ = self.squash_fixture()
        client = self.client([reply("PREPARED"),reply("OFFERED"),reply("RUNNING")])
        r = nm.Reservation(client,self.journal(),self.selection)
        r.prepare(); r.handoff(); r.attach(Mock())
        self.assertEqual(r.running_interval(),5)
        for phase, verified, total, expected in (
                ("COMPLETE",63,64,5),("RUNNING",64,64,5),
                ("COMPLETE",64,64,10),("COMPLETE",0,0,5)):
            r.progress = dict(phase=phase,bytes_verified=verified,bytes_total=total,background_rate=0)
            self.assertEqual(r.running_interval(),expected)

    def test_r33_fix1_squashfs_waiter_preserves_worker_command(self):
        reply, _ = self.squash_fixture()
        session = native_session.NativeSession((None, None), (None, None), VARIANT)
        platform = Mock(root=Path("/fixture"))
        platform.runtime_options.return_value = ["--property=InaccessiblePaths=-/storage/.mnt",
                                                 "--property=ReadWritePaths=/run/masqelec-retro-runtime"]
        lane = Path("/run/masqelec-native-1234567890abcdef")
        with patch.object(native_session.subprocess,"Popen") as start:
            waiter = session.start_native(platform,lane,[],cloud_variant=VARIANT,
                                           squashfs_reservation=self.selection.reservation)
        self.assertIs(waiter,start.return_value)
        command = start.call_args.args[0]
        self.assertEqual(command[:2],("/usr/bin/systemd-run","--wait"))
        self.assertIn("--property=StandardOutput=journal",command)
        self.assertEqual(command[-3:],("cloud-squashfs",VARIANT,self.selection.reservation.replace("-","")))
        platform.call.assert_not_called()

    def test_r33_progress_can_be_unknown_but_cannot_overstate_preload(self):
        raw = dict(phase="VALIDATING", bytes_total=64, bytes_required=None,
                   bytes_verified=0, background_rate=0)
        self.assertEqual(nm.progress(raw), raw)
        with self.assertRaises(ProtocolError):
            nm.progress(dict(raw, bytes_verified=1))
        reply, _ = self.squash_fixture()
        bad = reply("PREPARED")
        bad["progress"]["bytes_verified"] = 8
        r = nm.Reservation(self.client([bad]), self.journal(), self.selection)
        with self.assertRaises(ProtocolError):
            r.prepare()


class LauncherProbe(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"),"host C compiler unavailable")
    def test_spanish_seed_preserves_existing_and_denies_symlink(self):
        include=Path(__file__).resolve().parents[1]/"tools/src"
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            source=folder/"probe.c"
            source.write_text('#define _GNU_SOURCE\n#include "native-cloud-gate.h"\n'
                              'int main(int argc,char **argv){if(argc!=3)return 2;'
                              'return (strcmp(argv[1],"seed")==0?native_cloud_spanish(argv[2]):'
                              'native_cloud_attach(argv[2]))?0:1;}\n')
            binary=folder/"probe"
            subprocess.run(["cc","-Wall","-Wextra","-Werror","-std=c11","-I",str(include),str(source),"-o",str(binary)],
                           check=True,capture_output=True)
            saves=folder/"saves"
            saves.mkdir()
            command=[str(binary),"seed",str(saves)]
            subprocess.run(command,check=True)
            settings=saves/"settings.txt"
            self.assertEqual(settings.read_text(),"language=1\n")
            settings.write_text("language=2\ncustom=1\n")
            subprocess.run(command,check=True)
            self.assertEqual(settings.read_text(),"language=2\ncustom=1\n")
            settings.unlink()
            target=folder/"outside"
            target.write_text("untouched")
            settings.symlink_to(target)
            self.assertEqual(subprocess.run(command).returncode,1)
            self.assertEqual(target.read_text(),"untouched")
