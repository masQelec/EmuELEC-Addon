"""Supervisor pilot lifecycle; no systemd or real Cloud activation."""
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from download_runtime import Pilot, Lifecycle, CATALOG, TRANSITION, launch_gate
from usb_persistence import Broker, frame
import test_download_host as host_fixture
from gaming_session import token_for


class Life:
    def __init__(self):
        self.current = (10,100)
        self.exited = True
        self.other = os.getpid() + 1
        self.foreign = os.getpid() + 2
        self.members = {os.getpid(), self.other}

    def ready(self):
        return self.current

    def game_exited(self):
        return self.exited

    def peer(self,pid,*,launch=False,library=False):
        if pid not in self.members or ((launch or library) and self.current is not None):
            raise PermissionError("Wrong peer")
        return pid, 500


# Use composition instead of subclassing Host to avoid discovering all its
# tests a second time.
class Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        host_fixture.Host.setUpClass()
        cls.addClassCleanup(host_fixture.Host.doClassCleanups)

    def setUp(self):
        self.host = host_fixture.Host()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.life = Life()
        self.navigation = SimpleNamespace(library="fixture",games={"game":{"platform":"gba"}})
        self.token = token_for("fixture","gba","game")

    def pilot(self, owner):
        return Pilot(owner,self.life,self.navigation,self.host.observe)

    def test_native_download_is_not_admitted(self):
        self.navigation.games["native"] = {"platform":"ports","format":"native"}
        with self.host.owner() as owner:
            pilot = self.pilot(owner)
            pilot.tick()
            native = token_for("fixture","ports","native")
            self.assertNotIn(native,pilot.tokens)
            with self.assertRaises(KeyError):
                pilot.request(os.getpid(),{"op":"r29-enqueue","secret":"unused","token":native,"uuid":"USB-A"})

    def test_snapshot_projects_token_only_for_current_signed_library(self):
        owner = Mock()
        owner.snapshot.return_value = {"jobs": [
            {"game":"game", "library":"fixture"}, {"game":"game", "library":"other"},
            {"game":"missing", "library":"fixture"}]}
        jobs = self.pilot(owner).snapshot()["jobs"]
        self.assertEqual([row["token"] for row in jobs], [self.token, "", ""])

    def test_dispatcher_gate_same_peer_return_and_next_launch(self):
        with self.host.owner() as owner:
            pilot = self.pilot(owner)
            pilot.tick()
            self.assertEqual(owner.admission.phase,"BROWSING")
            self.life.current = None
            broker = Broker(Path(self.host.tmp.name)/"broker",(),download_pilot=pilot)
            stream = BytesIO(json.dumps({"op":"r29-launch","secret":broker.secret,"token":self.token}).encode()+b"\n")
            broker.request(stream,peer_pid=os.getpid())
            self.assertEqual(json.loads(stream.getvalue().splitlines()[-1]),{"ready":True})
            self.assertEqual(owner.admission.phase,"GAME")
            with self.assertRaises(PermissionError):
                pilot.bridge(self.life.other,self.token)
            with self.assertRaises(PermissionError):
                pilot.bridge(os.getpid(),"f"*64)
            pilot.bridge(os.getpid(),self.token)
            with self.assertRaises(PermissionError):
                pilot.bridge(os.getpid(),self.token)
            with patch.object(owner,"tick",wraps=owner.tick) as tick:
                pilot.tick()
                tick.assert_not_called()
            self.life.current = (11,200)
            self.life.exited = False
            pilot.tick()
            self.assertEqual(owner.admission.phase,"GAME")
            self.life.exited = True
            pilot.tick()
            self.assertEqual(owner.admission.phase,"BROWSING")
            self.assertIsNone(pilot.claim)
            pilot.finish()

    def test_real_broker_socket(self):
        import socket
        try:
            with socket.socket(socket.AF_UNIX):
                pass
        except PermissionError:
            self.skipTest("AF_UNIX unavailable in test sandbox")
        with self.host.owner() as owner:
            pilot = self.pilot(owner)
            pilot.tick()
            self.life.current = None
            with Broker(Path(self.host.tmp.name)/"broker",(),download_pilot=pilot) as credential:
                launch_gate(credential,self.token)
                self.assertEqual(owner.admission.phase,"GAME")
            pilot.finish()

    def test_launch_pending_bound_to_original_peer(self):
        with self.host.owner() as owner:
            pilot = self.pilot(owner)
            pilot.tick()
            self.life.current = None
            with patch.object(owner,"pause_for_launch",return_value=False):
                self.assertFalse(pilot.authorize(os.getpid(),self.token))
                with self.assertRaises(PermissionError):
                    pilot.authorize(self.life.other,self.token)
            self.assertTrue(pilot.authorize(os.getpid(),self.token))
            pilot.finish()

    def test_reject_foreign_enqueue_and_launch_with_renderer(self):
        with self.host.owner() as owner:
            pilot = self.pilot(owner)
            pilot.tick()
            with self.assertRaises(PermissionError):
                pilot.authorize(os.getpid(),self.token)
            with self.assertRaises(PermissionError):
                pilot.request(self.life.foreign,{"op":"r29-enqueue","secret":"unused","token":self.token,"uuid":"USB-A"})
            with self.assertRaises(KeyError):
                pilot.request(os.getpid(),{"op":"r29-enqueue","secret":"unused","token":"f"*64,"uuid":"USB-A"})
            pilot.finish()

    def test_no_pilot_gate_preserves_existing_launch(self):
        launch_gate(None,self.token)
        launch_gate({"secret":"old","socket":"old"},self.token)
        with self.assertRaises(PermissionError):
            launch_gate({"download_pilot":False},self.token)

    def test_library_refresh_requires_stopped_renderer_and_uses_host_inventory(self):
        with self.host.owner() as owner:
            pilot = self.pilot(owner)
            pilot.tick()
            observe = Mock(return_value=((), ()))
            broker = Broker(Path(self.host.tmp.name)/"broker",(),download_pilot=pilot,refresh_library=observe)
            def request(op, pid=os.getpid()):
                stream = BytesIO(json.dumps({"op":op,"secret":broker.secret}).encode()+b"\n")
                broker.request(stream,peer_pid=pid)
                return json.loads(stream.getvalue().splitlines()[-1])
            with self.assertRaises(PermissionError):
                request("r29-library")
            observe.assert_not_called()
            self.life.current = None
            with self.assertRaises(PermissionError):
                request("r29-library",pid=self.life.foreign)
            reply = request("r29-library")
            self.assertEqual(reply["writable"],{})
            self.assertEqual(len(reply["completion"]),64)
            observe.assert_called_once()
            self.assertEqual(request("r29-library-status"),reply)
            observe.assert_called_once()
            pilot.finish()

    def test_new_system_does_not_break_existing_catalog_commit(self):
        from usb_gamelist import reconcile
        from library import Entry
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            entry = Entry("usb-A:gba/game.gba","gba","game","usb-A",root/"game.gba","LOCAL",True)
            source = SimpleNamespace(identity="usb-A",readonly=False)
            reconcile((entry,), (source,), root, None, lambda entry:"0"*64)

    def test_legacy_broker_rejects_download_operation(self):
        broker = Broker(Path(self.host.tmp.name)/"broker",())
        request = BytesIO(json.dumps({"op":"r29-launch","secret":broker.secret,"token":self.token}).encode()+b"\n")
        with self.assertRaises(PermissionError):
            broker.request(request,peer_pid=os.getpid())


class Renderer(unittest.TestCase):
    def test_readiness_requires_matching_process_start(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root/"bin").mkdir()
            exe = root/"bin/emulationstation"
            exe.write_bytes(b"fixture")
            proc = root/"proc/10"
            proc.mkdir(parents=True)
            (proc/"exe").symlink_to(exe)
            # Field 22 (starttime) is field index 19 after the command name.
            (proc/"stat").write_text("10 (emulationstation) S "+"0 "*18+"100 0")
            platform = SimpleNamespace(proc=root/"proc",root=root,cgroup_pids=lambda group:{10})
            lifecycle = Lifecycle(platform,SimpleNamespace(state={}))
            def reply(mono):
                return SimpleNamespace(stdout=json.dumps({"MESSAGE":"R27 VISUAL ES_MENU_RENDER",
                    "__MONOTONIC_TIMESTAMP":str(mono)}))
            platform.call = Mock(return_value=reply(0))
            self.assertIsNone(lifecycle.ready())
            platform.call.return_value = reply(10**9)
            self.assertEqual(lifecycle.ready(),(10,100))
            platform.call.reset_mock()
            self.assertEqual(lifecycle.ready(),(10,100))
            platform.call.assert_not_called()
            # Same PID after reuse cannot inherit the prior renderer ticket.
            (proc/"stat").write_text("10 (emulationstation) S "+"0 "*18+"200000000 0")
            self.assertIsNone(lifecycle.ready())
