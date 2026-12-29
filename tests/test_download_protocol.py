"""Contract fixtures from R30-C DOWNLOAD_V1.md; real Ed25519 verification."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from download_protocol import (Client, authenticate, DOMAIN, LIBRARY, BLOCK, PAGE,
                               sha, State, MAX_MANIFEST)
from download_transfer import Transfer
from download_queue import Job
from gaming_mixed import canonical
from gaming_ipc import DOWNLOAD, DOWNLOAD_OPS, BULK, Gateway

REV = "a"*64
PATH = "roms/gba/Fixture.gba"
GAME = "gc-" + sha((LIBRARY+"\0"+PATH).encode())[:32]
REMOTE = "b"*32
CID = "c"*32


class Wire:
    def __init__(self, raw, data):
        self.raw, self.data, self.calls = raw, data, []
        self.state, self.epoch = "RUNNING", 1
        self.corrupt, self.lost = False, False

    def role(self):
        return "MASTER"

    def download(self, operation, **fields):
        self.calls.append((operation, fields))
        base = dict(version=DOWNLOAD, result="OK")
        if operation == "capabilities":
            return dict(base, operations=sorted(DOWNLOAD_OPS), block_bytes=BLOCK,
                        manifest_page_bytes=PAGE, manifest_max_bytes=MAX_MANIFEST,
                        max_resources=32, active_transfers=1, concurrent_reads=1,
                        destination_owner="EMUELEC", progress_owner="EMUELEC", production=False)
        if operation == "manifest":
            off = fields["offset"]
            assert fields["manifest_digest"] == (sha(self.raw) if off else None)
            raw = self.raw[off:off+PAGE]
            return dict(base, manifest_digest=sha(self.raw), total_bytes=len(self.raw),
                        offset=off, bytes=len(raw), sha256=sha(raw),
                        data=base64.b64encode(raw).decode())
        if operation == "read":
            off, count = fields["offset"], fields["count"]
            raw = self.data[off:off+count]
            if self.corrupt:
                raw = b"x"*count
            return dict(base, transfer_id=REMOTE, epoch=fields["epoch"],
                        resource_id=fields["resource_id"], offset=off, bytes=count,
                        sha256=sha(raw), data=base64.b64encode(raw).decode())
        if operation == "start" and self.lost:
            self.lost = False
            raise TimeoutError("Lost start reply")
        if operation == "pause":
            self.state, self.epoch = "PAUSED", self.epoch+1
        if operation == "resume":
            assert fields["epoch"] == self.epoch
            self.state, self.epoch = "RUNNING", self.epoch+1
        if operation == "cancel":
            self.state, self.epoch = "CANCELLED", self.epoch+1
        if operation == "complete":
            self.state, self.epoch = "COMPLETED", self.epoch+1
        return dict(base, transfer_id=REMOTE, game_id=GAME, resource_revision=REV,
                    manifest_digest=sha(self.raw), state=self.state, epoch=self.epoch,
                    total_bytes=len(self.data), verified_source_bytes=len(self.data), reason=None,
                    source_quiescent=self.state in ("PAUSED","COMPLETED","CANCELLED"))


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        folder = Path(cls.tmp.name)
        cls.private = folder / "key"
        cls.public = folder / "public"
        subprocess.run(["/usr/bin/openssl","genpkey","-algorithm","ED25519","-out",str(cls.private)],
                       check=True, capture_output=True)
        subprocess.run(["/usr/bin/openssl","pkey","-in",str(cls.private),"-pubout","-out",str(cls.public)],
                       check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def sign(self, body):
        message = Path(self.tmp.name)/"message"
        message.write_bytes(DOMAIN+sha(canonical(body)).encode())
        sig = subprocess.run(["/usr/bin/openssl","pkeyutl","-sign","-rawin","-inkey",str(self.private),
                              "-in",str(message)], check=True,capture_output=True).stdout
        return canonical(dict(body=body,signature=base64.b64encode(sig).decode()))

    def body(self, data):
        return dict(schema=DOWNLOAD,library=LIBRARY,game_id=GAME,resource_revision=REV,
                    system="gba",romset=None,entrypoint=PATH,total_bytes=len(data),
                    resources=[dict(id="r-"+sha(PATH.encode())[:32],path=PATH,kind="primary",
                        bytes=len(data),revision=REV,sha256=sha(data),
                        range_integrity={"chunk_bytes":BLOCK,"digests":[sha(data[i:i+BLOCK])
                                         for i in range(0,len(data),BLOCK)]})])

    def setUp(self):
        self.data = b"a"*BLOCK+b"final"
        self.raw = self.sign(self.body(self.data))
        self.wire = Wire(self.raw,self.data)
        self.client = Client(self.wire,authorized_pilot=True)
        self.fields = dict(library=LIBRARY,game=GAME,revision=REV,system="gba",
                           key_reader=self.public.read_bytes)
        self.manifest = self.client.manifest(**self.fields)
        self.job = Job(CID,LIBRARY,GAME,REV,"USB-FIXTURE",len(self.data))

    def test_signed_manifest_and_exact_range(self):
        self.assertEqual(self.manifest.plan.entrypoint,"Fixture.gba")
        state = self.client.start(self.manifest,CID)
        self.assertEqual(self.client.read(self.manifest,state,"Fixture.gba",BLOCK,5),b"final")
        self.wire.corrupt = True
        with self.assertRaises(ValueError):
            self.client.read(self.manifest,state,"Fixture.gba",BLOCK,5)

    def test_signature_tamper_and_revision(self):
        doc = json.loads(self.raw)
        doc["body"]["resources"][0]["sha256"] = "0"*64
        raw = canonical(doc)
        with self.assertRaises(ValueError):
            authenticate(raw,manifest_digest=sha(raw),**self.fields)
        with self.assertRaises(ValueError):
            authenticate(self.raw,manifest_digest=sha(self.raw),**dict(self.fields,revision="d"*64))

    def test_invalid_path_and_unsupported_dependencies(self):
        body = self.body(self.data)
        body["resources"][0]["path"] = "roms/gba/../evil.gba"
        raw = self.sign(body)
        with self.assertRaises(ValueError):
            authenticate(raw,manifest_digest=sha(raw),**self.fields)

    def test_requires_explicit_pilot_and_master(self):
        with self.assertRaises(PermissionError):
            Client(self.wire)
        with patch.object(self.wire,"role",return_value="CLIENT"):
            with self.assertRaises(PermissionError):
                Client(self.wire,authorized_pilot=True)

    def test_uncertain_start_reloads_exact_request_id(self):
        persisted = {}
        def access(kind, raw=None):
            if raw is None:
                return persisted.get(kind)
            persisted[kind] = raw
        t = Transfer(self.client,self.job,access,self.manifest,key_reader=self.public.read_bytes)
        self.wire.lost = True
        with self.assertRaises(TimeoutError):
            t.start()
        self.assertTrue(json.loads(persisted["wire"])["intent"])
        recovered = Transfer(self.client,replace(self.job,phase="RECOVERING",epoch=2),
                             access,key_reader=self.public.read_bytes)
        state = recovered.start()
        self.assertEqual(state.transfer_id,REMOTE)
        self.assertEqual([x[1]["request_id"] for x in self.wire.calls if x[0]=="start"],[CID,CID])
        self.assertEqual(json.loads(persisted["wire"])["remote"],REMOTE)
        paused = recovered.control("pause")
        self.assertFalse(recovered.stopped(paused,worker_joined=False))
        self.assertTrue(recovered.stopped(paused,worker_joined=True))
        self.assertEqual(recovered.control("resume",epoch=paused.epoch).state,"RUNNING")

    def test_complete_requires_local_proof_and_join(self):
        persisted = {}
        def access(kind, raw=None):
            if raw is None:
                return persisted.get(kind)
            persisted[kind] = raw
        t = Transfer(self.client,self.job,access,self.manifest,key_reader=self.public.read_bytes)
        t.start()
        with self.assertRaises(RuntimeError):
            t.complete(verify_publication=lambda:True,worker_joined=False)
        with self.assertRaises(ValueError):
            t.complete(verify_publication=lambda:False,worker_joined=True)
        self.assertEqual(t.complete(verify_publication=lambda:True,worker_joined=True).state,"COMPLETED")

    def test_invalid_state_binding(self):
        reply = self.wire.download("start")
        reply["manifest_digest"] = "0"*64
        with self.assertRaises(ValueError):
            self.client._state(reply,self.manifest)

    def test_manifest_and_read_use_bulk_without_enlarging_control(self):
        self.assertIn((DOWNLOAD,"read"),BULK)
        from unittest.mock import Mock
        gateway = Gateway.__new__(Gateway)
        gateway.bulk, gateway.control = Mock(),Mock()
        gateway.download("manifest",offset=0)
        gateway.download("read",offset=0)
        gateway.download("pause",transfer_id=REMOTE)
        self.assertEqual(gateway.bulk.request.call_count,2)
        self.assertEqual(gateway.control.request.call_count,1)

    def test_wire_worker_and_queue_install(self):
        import os,time
        from download_journal import open_queue
        from download_queue import Context
        from download_task import Task
        from path_trust import descriptor_mount
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            usb, private = root/"usb", root/"private"
            usb.mkdir()
            private.mkdir(mode=0o700)
            ufd = os.open(usb,os.O_RDONLY|os.O_DIRECTORY)
            pfd = os.open(private,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with open_queue(pfd,with_recovery=True) as (queue,store):
                    t = Transfer(self.client,self.job,store.wire_access(self.job),self.manifest,
                                 key_reader=self.public.read_bytes)
                    rec = store.open(self.job,t.manifest.plan,peak_bytes=self.job.total+4096,
                                     reserve_bytes=4096,internal_required_bytes=4096)
                    queue.enqueue(self.job)
                    action = queue.next_action(Context("CATALOG",True,True),ready_ids=[CID])
                    task = Task(t,rec,ufd,descriptor_mount(ufd),inspect=lambda:True,write=lambda:True)
                    task.start(action.epoch)
                    outcome = None
                    for _ in range(500):
                        outcome = task.poll()
                        if outcome:
                            break
                        time.sleep(.005)
                    self.assertIsNotNone(outcome)
                    self.assertEqual(outcome.outcome,"COMPLETE")
                    queue.acknowledge(outcome.transfer_id,outcome.epoch,outcome.outcome,done=outcome.done)
                    self.assertEqual(queue.snapshot()[0].phase,"COMPLETE")
                    files = list(usb.rglob("Fixture.gba"))
                    self.assertEqual(len(files),1)
                    self.assertEqual(files[0].read_bytes(),self.data)
            finally:
                os.close(ufd)
                os.close(pfd)

    def test_wire_worker_pause_during_inflight_read(self):
        import os,time,threading
        from download_journal import open_queue
        from download_queue import Context
        from download_task import Task
        from path_trust import descriptor_mount
        began, release = threading.Event(),threading.Event()
        real = self.wire.download
        def delayed(operation,**fields):
            if operation == "read":
                began.set()
                if not release.wait(5):
                    raise TimeoutError("test read")
            return real(operation,**fields)
        self.wire.download = delayed
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            usb,private = root/"usb",root/"private"
            usb.mkdir()
            private.mkdir(mode=0o700)
            ufd = os.open(usb,os.O_RDONLY|os.O_DIRECTORY)
            pfd = os.open(private,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with open_queue(pfd,with_recovery=True) as (queue,store):
                    t = Transfer(self.client,self.job,store.wire_access(self.job),self.manifest,
                                 key_reader=self.public.read_bytes)
                    rec = store.open(self.job,t.manifest.plan,peak_bytes=self.job.total+4096,
                                     reserve_bytes=4096,internal_required_bytes=4096)
                    queue.enqueue(self.job)
                    action = queue.next_action(Context("CATALOG",True,True),ready_ids=[CID])
                    task = Task(t,rec,ufd,descriptor_mount(ufd),inspect=lambda:True,write=lambda:True)
                    task.start(action.epoch)
                    try:
                        self.assertTrue(began.wait(3))
                        pause = queue.next_action(Context("TRANSITION",True,False),ready_ids=[])
                        self.assertEqual(pause.operation,"PAUSE")
                        task.request_stop()
                        self.assertIsNone(task.poll())
                        self.assertFalse(queue.handoff_ready())
                    finally:
                        release.set()
                    outcome = None
                    for _ in range(500):
                        outcome = task.poll()
                        if outcome:
                            break
                        time.sleep(.005)
                    self.assertIsNotNone(outcome)
                    self.assertEqual((outcome.outcome,outcome.done),("PAUSED",0))
                    queue.acknowledge(CID,outcome.epoch,outcome.outcome,done=outcome.done)
                    self.assertTrue(queue.handoff_ready())
                    action = queue.next_action(Context("CATALOG",True,True),ready_ids=[CID])
                    task.start(action.epoch)
                    outcome = None
                    for _ in range(500):
                        outcome = task.poll()
                        if outcome:
                            break
                        time.sleep(.005)
                    self.assertIsNotNone(outcome)
                    self.assertEqual(outcome.outcome,"COMPLETE")
            finally:
                os.close(ufd)
                os.close(pfd)
