"""Opt-in bilateral test against the published Cloud checkout, not a deployed addon.

CLOUD_R30_SOURCE=/path/to/service.cloud.masqelec (repository root).
Only temporary synthetic content and ephemeral Ed25519 keys are used.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from download_protocol import Client, LIBRARY
from download_queue import Job, Context
from download_journal import open_queue
from download_transfer import Transfer
from download_task import Task
from path_trust import descriptor_mount

REFERENCE = "e230e5ee68243e8260095d2b58f925977f2a42f4"
FIX1 = "60506b5a65f77398626e064c70a1f155e97d8b9e"


@unittest.skipUnless(os.environ.get("CLOUD_R30_SOURCE"), "exact Cloud R30 source not configured")
class Bilateral(unittest.TestCase):
    def test_published_provider_to_atomic_usb(self):
        checkout = Path(os.environ["CLOUD_R30_SOURCE"]).resolve(strict=True)
        revision_head = subprocess.check_output(["git","-C",str(checkout),"rev-parse","HEAD"],
                                                text=True).strip()
        self.assertIn(revision_head, (REFERENCE, FIX1))
        self.assertEqual(subprocess.check_output(["git","-C",str(checkout),"status","--porcelain",
                                                 "--untracked-files=no"],text=True).strip(),"")
        sys.path.insert(0,str(checkout/"service.cloud.masqelec"))
        self.addCleanup(sys.path.remove,str(checkout/"service.cloud.masqelec"))
        from lib import gaming_download as server, gaming_download_manifest as m
        data = b"fixture"*160000+b"tail"
        path = "roms/gba/Fixture.gba"
        game = m.nav.game_id(path)
        revision = "a"*64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = root/"private.pem"
            subprocess.run(["/usr/bin/openssl","genpkey","-algorithm","ED25519","-out",str(private)],
                           check=True,capture_output=True)
            public = subprocess.check_output(["/usr/bin/openssl","pkey","-in",str(private),"-pubout"])
            item = dict(path=path,kind="primary",revision=revision,bytes=len(data),sha256=m.c.digest(data))
            body = dict(schema=m.VERSION,library=LIBRARY,game_id=game,resource_revision=revision,
                        system="gba",romset=None,entrypoint=path,total_bytes=len(data),
                        resources=[dict(item,id=m.resource_id(path),range_integrity=dict(chunk_bytes=m.CHUNK,
                          digests=[m.c.digest(data[i:i+m.CHUNK]) for i in range(0,len(data),m.CHUNK)]))])
            signed = m.sign(body,private.read_bytes(),public)
            manifests = root/"manifests"
            manifests.mkdir(mode=0o700)
            store = m.Store(manifests,lambda gid: ("gba",None,revision,[item]),lambda:public)
            store.put(signed)
            ledger = server.Ledger(root/"cloud-state")
            self.addCleanup(ledger.close)
            class Source:
                def idle(self):
                    return True
                def read(self, resource, offset, count):
                    return data[offset:offset+count]
            if revision_head == FIX1:
                from lib import gaming_download_navigation as nav, quiesce as q, gaming
                boot = "11111111-2222-4333-8444-555555555555"
                session = "22222222-3333-4444-8555-666666666666"
                boot_file = root/"boot"
                boot_file.write_text(boot)
                gate = root/"quiesce"
                gate.mkdir(mode=0o700)
                q.write_state(gate, gaming.SESSION, dict(boot_id=boot,id=session,mode="GAMING",
                                                         source="USB",kodi_invocation="fixture"))
                browse = nav.Navigation(gate,boot=boot_file,game_probe=lambda:("EXITED",None))
                provider = server.Controller(ledger,store,Source(),browse.permitted,browse=browse)
            else:
                provider = server.Controller(ledger,store,Source(),lambda:True)
            class Gateway:
                def role(self):
                    return "MASTER"
                def download(self, operation, **fields):
                    return provider.handle_request({"operation":operation,**fields})
            c = Client(Gateway(),authorized_pilot=True)
            if revision_head == FIX1:
                self.assertFalse(browse.permitted())
                entered = c.navigation("navigation-enter",boot=boot,session=session,ready=True)
                self.assertTrue(browse.permitted())
                # Fence without an active transfer and exercise both real
                # provider pause phases and token rotation.
                self.assertEqual(c.navigation("launch-pause",boot=boot,session=session,
                                              token=entered.token,ready=False).phase,"PAUSING")
                self.assertFalse(browse.permitted())
                ready = c.navigation("launch-pause",boot=boot,session=session,
                                     token=entered.token,ready=True)
                self.assertEqual(ready.phase,"LAUNCH_READY")
                self.assertTrue(ready.source_quiescent)
                returned = c.navigation("navigation-return",boot=boot,session=session,
                                         token=entered.token,ready=True)
                self.assertNotEqual(returned.token,entered.token)
                self.assertTrue(browse.permitted())
            manifest = c.manifest(library=LIBRARY,game=game,revision=revision,system="gba",
                                  key_reader=lambda:public)
            usb, local = root/"usb",root/"emuelec-state"
            usb.mkdir()
            local.mkdir(mode=0o700)
            job = Job("b"*32,LIBRARY,game,revision,"USB-PILOT",len(data))
            ufd = os.open(usb,os.O_RDONLY|os.O_DIRECTORY)
            lfd = os.open(local,os.O_RDONLY|os.O_DIRECTORY)
            try:
                if revision_head == FIX1:
                    from download_host import open_owner
                    from download_storage import Volume
                    from storage import Source
                    mount = descriptor_mount(ufd)
                    context = Context("CATALOG",True,True)
                    def observe():
                        return {"usb":(Volume("USB-PILOT",usb,mount,"ext4",10**9,0,10**9,False),),
                                "internal":Volume("internal",local,mount,"ext4",10**9,0,10**9,False)}
                    with open_owner(lfd,c,observe,boot=boot,session=session,
                                    frontend_ready=lambda:True,game_exited=lambda:True,
                                    permitted_volume=lambda uuid:uuid=="USB-PILOT",
                                    folder="roms",common_layout=False,key_reader=lambda:public) as owner:
                        self.assertTrue(owner.recover(context))
                        identity = owner.enqueue(manifest,"USB-PILOT")
                        for _ in range(1000):
                            owner.tick()
                            if owner.completed:
                                break
                            time.sleep(.005)
                        self.assertEqual(owner.completed,[(identity,manifest.plan)])
                        source = Source("usb-USB-PILOT",usb/"roms",False,None,usb,mount)
                        self.assertEqual(owner.inspect_completed(identity,source).entry.path.read_bytes(),data)
                        self.assertTrue(owner.pause_for_launch())
                        self.assertFalse(browse.permitted())
                        self.assertTrue(owner.returned(context))
                        self.assertTrue(browse.permitted())
                        self.assertTrue(owner.stop())
                    return
                with open_queue(lfd,with_recovery=True) as (queue,recovery):
                    transfer = Transfer(c,job,recovery.wire_access(job),manifest,key_reader=lambda:public)
                    rec = recovery.open(job,manifest.plan,peak_bytes=len(data)+4096,
                                        reserve_bytes=4096,internal_required_bytes=4096)
                    queue.enqueue(job)
                    action = queue.next_action(Context("CATALOG",True,True),ready_ids=[job.transfer_id])
                    task = Task(transfer,rec,ufd,descriptor_mount(ufd),inspect=lambda:True,write=lambda:True)
                    task.start(action.epoch)
                    outcome = None
                    for _ in range(1000):
                        outcome = task.poll()
                        if outcome:
                            break
                        time.sleep(.005)
                    self.assertIsNotNone(outcome)
                    self.assertEqual(outcome.outcome,"COMPLETE")
                    queue.acknowledge(job.transfer_id,outcome.epoch,outcome.outcome,done=outcome.done)
                    self.assertEqual(ledger.get(transfer.row["remote"])["state"],"COMPLETED")
                    self.assertEqual(next(usb.rglob("Fixture.gba")).read_bytes(),data)
            finally:
                os.close(ufd)
                os.close(lfd)
                ledger.close()
