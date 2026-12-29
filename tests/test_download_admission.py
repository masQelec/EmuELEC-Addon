"""Contract fixture from Cloud 60506b5 DOWNLOAD_V1.md."""
import unittest
from unittest.mock import patch
from download_protocol import Client, DOWNLOAD, DOWNLOAD_OPS, DOWNLOAD_NAV_OPS, DOWNLOAD_NAVIGATION
from download_admission import Admission
from download_controller import Controller
from download_queue import Queue, Context
from gaming_v1 import ProtocolError
from test_download_controller import Adapter, PLAN

BOOT = "11111111-2222-4333-8444-555555555555"
SESSION = "22222222-3333-4444-8555-666666666666"
TOKEN = "a"*32
NEW = "b"*32
REMOTE = "c"*32
IDLE = Context("CATALOG", True, True)


class Wire:
    def __init__(self):
        self.ops = []
        self.phase = None
        self.token = TOKEN
        self.authorized = False
        self.quiet = True
        self.transfer = (None, None, None)
        self.mutate = {}
        self.lost = None
        self.extension = True

    def role(self):
        return "MASTER"

    def download(self, operation, **fields):
        self.ops.append((operation, fields))
        base = dict(version=DOWNLOAD, result="OK")
        if operation == "capabilities":
            return dict(base, operations=sorted(DOWNLOAD_OPS | (DOWNLOAD_NAV_OPS if self.extension else set())),
                        **({"extensions":[DOWNLOAD_NAVIGATION]} if self.extension else {}),
                        block_bytes=1048576, manifest_page_bytes=32768, manifest_max_bytes=8388608,
                        max_resources=32, active_transfers=1, concurrent_reads=1,
                        destination_owner="EMUELEC", progress_owner="EMUELEC", production=False)
        assert fields["boot"] == BOOT and fields["session"] == SESSION
        if operation == "navigation-status" and self.phase is None:
            return dict(base, result="BLOCKED", reason="NAVIGATION_UNREGISTERED")
        if operation == "navigation-enter":
            assert fields["frontend_ready"] is True
            self.phase, self.authorized = "BROWSING", True
        if operation == "launch-pause":
            assert fields["token"] == self.token
            self.authorized = False
            if self.phase != "LAUNCH_READY":
                self.phase = "LAUNCH_READY" if fields["writer_quiescent"] and self.quiet else "PAUSING"
        if operation == "navigation-return":
            assert fields["token"] == self.token and fields["frontend_ready"] is True
            self.token, self.phase, self.authorized = NEW, "BROWSING", True
        if self.lost == operation:
            self.lost = None
            raise TimeoutError("Lost acknowledgement")
        return dict(base, extension=DOWNLOAD_NAVIGATION, boot=BOOT, session=SESSION, token=self.token,
                    phase=self.phase, source_quiescent=self.quiet, navigation_authorized=self.authorized,
                    transfer_id=self.transfer[0], transfer_epoch=self.transfer[1], transfer_state=self.transfer[2]) | self.mutate


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.wire = Wire()
        self.client = Client(self.wire, authorized_pilot=True)
        self.adapter = Adapter()
        self.owner = Controller(Queue(save=lambda _:None), self.adapter)
        self.assertTrue(self.owner.confirm_recovery())
        self.writer = True
        self.frontend = True
        self.exited = True
        self.calls = []
        self.expected_remote = None
        self.admission = Admission(self.client, self.owner, boot=BOOT, session=SESSION,
                                   stop_writer=lambda:self.calls.append("stop"),
                                   writer_quiescent=lambda:self.writer,
                                   frontend_ready=lambda:self.frontend,
                                   game_exited=lambda:self.exited,
                                   verify_transfer=lambda s:s.transfer_id == self.expected_remote)

    def test_running_writer_and_source_both_required(self):
        self.assertIsNotNone(self.admission.enter(IDLE))
        job = self.owner.enqueue_verified(PLAN,"USB-A")
        self.owner.step(ready_ids=[job])
        self.writer = False
        self.wire.quiet = False
        self.wire.transfer = (REMOTE, 1, "PAUSING")
        self.expected_remote = REMOTE
        self.assertFalse(self.admission.pause())
        self.assertFalse(self.wire.ops[-1][1]["writer_quiescent"])
        self.assertEqual(self.owner.step(ready_ids=[job]).operation,"PAUSE")
        with self.assertRaises(PermissionError):
            self.admission.claim_launch()
        # Even a queue acknowledgment must not override a busy writer.
        self.owner.acknowledge(job,1,"PAUSED",done=25)
        self.assertFalse(self.admission.pause())
        self.writer = True
        self.assertFalse(self.admission.pause())
        self.wire.quiet = True
        self.wire.transfer = (REMOTE, 2, "PAUSED")
        self.assertTrue(self.admission.pause())
        self.assertTrue(self.admission.claim_launch())
        with self.assertRaises(PermissionError):
            self.admission.claim_launch()
        self.assertIsNone(self.owner.step(ready_ids=[job]))
        self.exited = False
        with self.assertRaises(PermissionError):
            self.admission.return_to_catalog(IDLE)
        self.exited = True
        self.assertEqual(self.admission.return_to_catalog(IDLE).token, NEW)
        self.assertEqual(self.owner.step(ready_ids=[job]).operation,"START")

    def test_lost_pause_and_return(self):
        self.admission.enter(IDLE)
        self.wire.lost = "launch-pause"
        with self.assertRaises(TimeoutError):
            self.admission.pause()
        self.assertTrue(self.owner.snapshot()["handoff_pending"])
        self.assertTrue(self.admission.pause())
        self.admission.claim_launch()
        self.wire.lost = "navigation-return"
        with self.assertRaises(TimeoutError):
            self.admission.return_to_catalog(IDLE)
        self.assertTrue(self.owner.snapshot()["handoff_pending"])
        self.assertEqual(self.admission.return_to_catalog(IDLE).token, NEW)
        self.assertEqual(sum(op=="navigation-return" for op,_ in self.wire.ops),1)

    def test_wrong_session_token_and_transfer_fail_closed(self):
        self.admission.enter(IDLE)
        for malformed in ({"session":BOOT},{"token":NEW},{"transfer_id":REMOTE,"transfer_epoch":1,
                           "transfer_state":"PAUSED"}):
            self.wire.mutate = malformed
            with self.assertRaises((ValueError, PermissionError)):
                self.admission.pause()
            self.assertTrue(self.owner.snapshot()["handoff_pending"])
        self.wire.mutate = {}
        self.assertTrue(self.admission.pause())

    def test_unsolicited_rotation_does_not_release_local_fence(self):
        self.admission.enter(IDLE)
        self.assertTrue(self.admission.pause())
        self.admission.claim_launch()
        self.wire.phase, self.wire.token, self.wire.authorized = "BROWSING", NEW, True
        with self.assertRaises(PermissionError):
            self.admission.return_to_catalog(IDLE)
        self.assertTrue(self.owner.snapshot()["handoff_pending"])

    def test_game_already_active_blocks_claim(self):
        self.admission.enter(IDLE)
        self.assertTrue(self.admission.pause())
        self.exited = False
        with self.assertRaises(PermissionError):
            self.admission.claim_launch()

    def test_recover_previous_fence_never_launches(self):
        self.wire.phase = "LAUNCH_READY"
        self.assertEqual(self.admission.recover(IDLE).token, NEW)
        with self.assertRaises(PermissionError):
            self.admission.claim_launch()

    def test_rearm_after_daemon_restart(self):
        self.wire.phase = "BROWSING"
        self.wire.authorized = False
        self.assertTrue(self.admission.recover(IDLE).authorized)
        self.assertEqual(self.wire.ops[-1][0], "navigation-enter")

    def test_leave_keeps_local_fence(self):
        self.admission.enter(IDLE)
        self.assertTrue(self.admission.leave())
        self.assertTrue(self.owner.snapshot()["handoff_pending"])
        self.assertTrue(self.admission.leave())

    def test_legacy_client_may_not_enter(self):
        self.wire.extension = False
        old = Client(self.wire, authorized_pilot=True)
        self.assertFalse(old.navigation_admission)
        with self.assertRaises(ValueError):
            old.navigation("navigation-enter",boot=BOOT,session=SESSION,ready=True)
