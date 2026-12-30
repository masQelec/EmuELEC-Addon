"""Real signed-envelope, byte writer and durable queue under FIX1 fixtures."""
from pathlib import Path
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from download_host import open_owner
from download_protocol import Client, LIBRARY, DOWNLOAD, DOWNLOAD_OPS, DOWNLOAD_NAVIGATION, DOWNLOAD_NAV_OPS
from download_storage import Volume
from path_trust import descriptor_mount
from test_download_admission import BOOT, SESSION, IDLE, Wire as NavigationWire
import test_download_protocol as fixture_protocol
from test_download_protocol import Wire as TransferWire, GAME, REV, REMOTE


class Wire(NavigationWire):
    def __init__(self, raw, data):
        super().__init__()
        self.content = TransferWire(raw,data)
        self.active = False
        self.content.state = "PAUSED"
        self.content.epoch = 1

    def download(self, operation, **fields):
        if operation in DOWNLOAD_NAV_OPS:
            if operation == "launch-pause" and self.active:
                if self.content.state == "RUNNING":
                    self.content.state = "PAUSED"
                    self.content.epoch += 1
            self.transfer = ((REMOTE,self.content.epoch,self.content.state) if self.active else (None,None,None))
            return super().download(operation,**fields)
        if operation == "capabilities":
            item = self.content.download(operation,**fields)
            return dict(item, operations=sorted(DOWNLOAD_OPS | DOWNLOAD_NAV_OPS),
                        extensions=[DOWNLOAD_NAVIGATION])
        if operation == "start" and not self.active:
            self.active = True
            self.content.state = "RUNNING"
        if operation in {"complete","cancel"}:
            self.active = False
        return self.content.download(operation,**fields)


class Host(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture_protocol.Contract.setUpClass()
        cls.addClassCleanup(fixture_protocol.Contract.tearDownClass)

    def setUp(self):
        fixture = fixture_protocol.Contract()
        self.fixture = fixture
        data = b"synthetic-gba" * 100
        self.data = data
        self.raw = fixture.sign(fixture.body(data))
        self.wire = Wire(self.raw,data)
        self.client = Client(self.wire,authorized_pilot=True)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.usb, self.state = base/"usb",base/"state"
        self.usb.mkdir()
        self.state.mkdir(mode=0o700)
        self.ufd = os.open(self.usb,os.O_RDONLY|os.O_DIRECTORY)
        self.fd = os.open(self.state,os.O_RDONLY|os.O_DIRECTORY)
        self.addCleanup(os.close,self.ufd)
        self.addCleanup(os.close,self.fd)
        self.mount = descriptor_mount(self.ufd)
        self.eligible = True
        self.exited = True
        self.frontend = True
        self.manifest = self.client.manifest(library=LIBRARY,game=GAME,revision=REV,
                            system="gba",key_reader=fixture.public.read_bytes)

    def observe(self):
        return {"usb":(Volume("USB-A",self.usb,self.mount,"ext4",10**9,0,10**9,False),),
                "internal":Volume("internal",self.state,self.mount,"ext4",10**9,0,10**9,False)}

    def owner(self,**kwargs):
        options = dict(boot=BOOT,session=SESSION,frontend_ready=lambda:self.frontend,
            game_exited=lambda:self.exited,permitted_volume=lambda u:self.eligible and u=="USB-A",
            folder="roms",common_layout=False,key_reader=self.fixture.public.read_bytes)
        return open_owner(self.fd,self.client,self.observe,**(options|kwargs))

    def test_signed_usb_install_and_new_launch_fence(self):
        with self.owner() as host:
            self.assertTrue(host.enter(IDLE))
            ident = host.enqueue(self.manifest,"USB-A")
            for _ in range(1000):
                host.tick()
                if host.completed:
                    break
                time.sleep(.002)
            self.assertEqual(host.completed,[(ident,self.manifest.plan)])
            rom = next(self.usb.rglob("Fixture.gba"))
            self.assertEqual(rom.read_bytes(),self.data)
            from storage import Source
            source = Source("usb-USB-A",self.usb/"roms",False,None,self.usb,self.mount)
            self.assertEqual(host.inspect_completed(ident,source).entry.path,rom)
            self.assertEqual(host.enqueue(self.manifest,"USB-A"),ident)
            from download_runtime import Pilot
            from types import SimpleNamespace
            from dispatcher import key_for
            entry = host.inspect_completed(ident,source).entry
            nav = SimpleNamespace(library=LIBRARY, games={GAME: {"platform":"gba", "resource_revision":REV}})
            pilot = Pilot(host,None,nav,self.observe)
            proof = pilot.catalog_aliases({key_for(entry):entry},{source.identity:(source,self.mount)}, host.queue.snapshot())
            self.assertEqual(len(proof),1)
            self.assertEqual(proof[0][1],key_for(entry))
            pilot.renderer = (1, 1)
            pilot.live_sources = lambda: (source,)
            self.assertEqual(pilot.external_state_required(host.queue.snapshot()), [proof[0][0]])
            live, = pilot.live_origins()
            self.assertEqual(live["source"], "usb")
            # An unchanged dependency closure is a display cache, not a
            # second authorization or transfer.
            with patch("download_personal.prove", side_effect=AssertionError("cache missed")):
                self.assertEqual(pilot.live_origins(), (live,))
            pilot.live_sources = lambda: ()
            self.assertEqual(pilot.live_origins()[0]["source"], "cloud")
            pilot.live_sources = lambda: (source,)
            self.assertEqual(pilot.live_origins()[0]["source"], "usb")
            rom.write_bytes(b"x"*len(self.data))
            self.assertEqual(pilot.catalog_aliases({key_for(entry):entry},{source.identity:(source,self.mount)},host.queue.snapshot()),[])
            self.assertEqual(pilot.live_origins()[0]["source"], "cloud")
            rom.write_bytes(self.data)
            self.assertEqual(pilot.live_origins()[0]["source"], "usb")
            self.assertTrue(host.pause_for_launch())
            self.assertEqual(pilot.live_origins(), ())
            self.assertIsNone(host.controller.step(ready_ids=[ident]))
            self.exited = False
            with self.assertRaises(PermissionError):
                host.returned(IDLE)
            self.exited = True
            self.assertTrue(host.returned(IDLE))
            self.assertTrue(host.stop())

    def test_wait_for_joined_writer_before_launch(self):
        from threading import Event
        started,release = Event(),Event()
        wire = self.wire.content
        original = wire.download
        def read(operation,**fields):
            if operation == "read":
                started.set()
                if not release.wait(5):
                    raise TimeoutError("test")
            return original(operation,**fields)
        with patch.object(wire,"download",side_effect=read):
            with self.owner() as host:
                self.assertTrue(host.enter(IDLE))
                ident = host.enqueue(self.manifest,"USB-A")
                host.tick()
                try:
                    self.assertTrue(started.wait(2))
                    self.assertFalse(host.pause_for_launch())
                    self.assertTrue(host.controller.snapshot()["handoff_pending"])
                    self.assertFalse(host.adapter.quiet())
                finally:
                    release.set()
                for _ in range(1000):
                    if host.pause_for_launch():
                        break
                    time.sleep(.002)
                self.assertEqual(host.admission.phase,"GAME")
                self.assertEqual(host.queue.snapshot()[0].phase,"PAUSED")
                self.assertFalse(list((self.usb/"roms").rglob("Fixture.gba")))
                self.assertEqual(sum(p.stat().st_size for p in self.usb.rglob("Fixture.gba")),0)
                self.assertTrue(host.returned(IDLE))
                for _ in range(1000):
                    host.tick()
                    if host.completed:
                        break
                    time.sleep(.002)
                self.assertEqual(host.completed,[(ident,self.manifest.plan)])

    def test_progress_only_after_durable_block(self):
        from threading import Event
        data = b"p"*(1024*1024)+b"tail"
        self.data = data
        self.raw = self.fixture.sign(self.fixture.body(data))
        self.wire = Wire(self.raw,data)
        self.client = Client(self.wire,authorized_pilot=True)
        self.manifest = self.client.manifest(library=LIBRARY,game=GAME,revision=REV,
                           system="gba",key_reader=self.fixture.public.read_bytes)
        entered,release = Event(),Event()
        wire = self.wire.content
        original = wire.download
        def read(operation,**fields):
            if operation == "read" and fields["offset"] > 0:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("test")
            return original(operation,**fields)
        with patch.object(wire,"download",side_effect=read):
            with self.owner() as host:
                self.assertTrue(host.enter(IDLE))
                ident = host.enqueue(self.manifest,"USB-A")
                host.tick()
                try:
                    self.assertTrue(entered.wait(2))
                    host.tick()
                    self.assertEqual(host.queue.snapshot()[0].done,1024*1024)
                    self.assertFalse(host.pause_for_launch())
                finally:
                    release.set()
                for _ in range(1000):
                    if host.pause_for_launch():
                        break
                    time.sleep(.002)
                self.assertEqual(host.queue.snapshot()[0].done,1024*1024)
                self.assertTrue(host.returned(IDLE))
                for _ in range(1000):
                    host.tick()
                    if host.completed:
                        break
                    time.sleep(.002)
                self.assertEqual(host.completed,[(ident,self.manifest.plan)])
                self.assertEqual(next(self.usb.rglob("Fixture.gba")).read_bytes(),data)
                offsets = [fields["offset"] for op,fields in wire.calls if op=="read"]
                self.assertEqual(offsets,[0,1024*1024,1024*1024])

    def test_restart_reconciles_queued_job(self):
        with self.owner() as host:
            self.assertTrue(host.enter(IDLE))
            ident = host.enqueue(self.manifest,"USB-A")
            self.assertEqual(host.queue.snapshot()[0].phase,"QUEUED")
        with self.owner() as host:
            self.assertTrue(host.recover(IDLE))
            for _ in range(1000):
                host.tick()
                if host.completed:
                    break
                time.sleep(.002)
            self.assertEqual(host.completed,[(ident,self.manifest.plan)])

    def test_cancel_before_start(self):
        with self.owner() as host:
            self.assertTrue(host.enter(IDLE))
            ident = host.enqueue(self.manifest,"USB-A")
            host.cancel(ident)
            host.tick()
            self.assertEqual(host.queue.snapshot()[0].phase,"CANCELLED")
            self.assertFalse(any(call[0]=="start" for call in self.wire.content.calls))
            self.assertTrue(host.pause_for_launch())

    def test_insufficient_usb_space(self):
        from dataclasses import replace
        original = self.observe
        def constrained():
            inventory = original()
            inventory["usb"] = tuple(replace(v,free=0) for v in inventory["usb"])
            return inventory
        with patch.object(self,"observe",side_effect=constrained):
            with self.owner() as host:
                self.assertTrue(host.enter(IDLE))
                with self.assertRaises(PermissionError):
                    host.enqueue(self.manifest,"USB-A")
                self.assertFalse(host.queue.snapshot())
                self.assertFalse(host.adapter.tasks)

    def test_restart_reconciles_durable_pause(self):
        from threading import Event
        started,release = Event(),Event()
        wire = self.wire.content
        original = wire.download
        def read(operation,**fields):
            if operation == "read":
                started.set()
                if not release.wait(5):
                    raise TimeoutError("test")
            return original(operation,**fields)
        with patch.object(wire,"download",side_effect=read):
            with self.owner() as host:
                self.assertTrue(host.enter(IDLE))
                ident = host.enqueue(self.manifest,"USB-A")
                host.tick()
                try:
                    self.assertTrue(started.wait(2))
                    self.assertFalse(host.pause_for_launch())
                finally:
                    release.set()
                for _ in range(1000):
                    if host.pause_for_launch():
                        break
                    time.sleep(.002)
                self.assertEqual(host.queue.snapshot()[0].phase,"PAUSED")
        with self.owner() as host:
            self.assertTrue(host.recover(IDLE))
            for _ in range(1000):
                host.tick()
                if host.completed:
                    break
                time.sleep(.002)
            self.assertEqual(host.completed,[(ident,self.manifest.plan)])

    def test_cannot_enqueue_unselected_volume(self):
        with self.owner() as host:
            self.assertTrue(host.enter(IDLE))
            self.eligible = False
            with self.assertRaises(PermissionError):
                host.enqueue(self.manifest,"USB-A")
            self.assertFalse(host.queue.snapshot())

    def test_durable_queue_refuses_changed_layout(self):
        with self.owner() as host:
            self.assertTrue(host.enter(IDLE))
            host.enqueue(self.manifest,"USB-A")
        # A queued job has durable manifest and layout before it could start.
        with self.owner(folder="other-roms") as host:
            with self.assertRaises(PermissionError):
                host.recover(IDLE)
            self.assertEqual(host.queue.snapshot()[0].phase,"QUEUED")
