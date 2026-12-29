from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Event
import os
import unittest

from download_controller import Controller, open_controller
from download_plan import Plan, Resource
from download_queue import Action, Context, Queue, decode

IDLE = Context("CATALOG", True, True)
GAME = Context("USB_GAME", True, True)
PLAN = Plan("library", "gba-game", "a" * 64, "b" * 64, "gba",
            "game.gba", (Resource("game.gba", 100, "c" * 64),))


class Adapter:
    def __init__(self):
        self.actions = []
        self.recovery = self.admission = self.ack = self.accept = True

    def verify_recovery(self, jobs):
        return self.recovery

    def verify_admission(self, plan, job):
        return self.admission

    def verify_ack(self, transfer_id, epoch, outcome, done):
        return self.ack

    def submit(self, action):
        self.actions.append(action)
        return self.accept


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.records = []
        self.adapter = Adapter()
        self.owner = Controller(Queue(save=self.records.append), self.adapter)
        self.owner.observe(IDLE)

    def admit(self, usb="USB-A"):
        return self.owner.enqueue_verified(PLAN, usb)

    def start(self):
        self.assertTrue(self.owner.confirm_recovery())
        job = self.admit()
        self.assertEqual(self.owner.step(ready_ids=[job]), Action("START", job, 1))
        return job

    def test_disabled_and_recovery_gate(self):
        disabled = Controller(Queue(save=self.records.append))
        disabled.observe(IDLE)
        self.assertFalse(disabled.confirm_recovery())
        self.assertFalse(disabled.snapshot()["available"])
        with self.assertRaises(RuntimeError):
            disabled.enqueue_verified(PLAN, "USB-A")
        self.assertIsNone(disabled.step())
        self.adapter.recovery = False
        self.assertFalse(self.owner.confirm_recovery())
        with self.assertRaises(RuntimeError):
            self.admit()
        self.adapter.recovery = True
        self.assertTrue(self.owner.confirm_recovery())
        self.adapter.admission = False
        with self.assertRaises(PermissionError):
            self.admit()
        self.assertEqual(self.records, [])

    def test_fence_waits_for_verified_pause(self):
        job = self.start()
        token = self.owner.begin_handoff()
        self.owner.observe(IDLE)
        self.assertFalse(self.owner.handoff_ready(token))
        self.assertEqual(self.owner.step(ready_ids=[job]), Action("PAUSE", job, 1))
        with self.assertRaises(RuntimeError):
            self.owner.finish_handoff(token, IDLE)
        self.adapter.ack = False
        with self.assertRaises(PermissionError):
            self.owner.acknowledge(job, 1, "PAUSED", done=30)
        self.assertFalse(self.owner.handoff_ready(token))
        self.adapter.ack = True
        self.owner.acknowledge(job, 1, "PAUSED", done=30)
        self.assertTrue(self.owner.handoff_ready(token))
        self.assertFalse(self.owner.handoff_ready("wrong"))
        self.owner.observe(GAME)
        self.assertIsNone(self.owner.step(ready_ids=[job]))
        with self.assertRaises(RuntimeError):
            self.owner.finish_handoff(token, GAME)
        self.owner.observe(IDLE)
        self.assertIsNone(self.owner.step(ready_ids=[job]))
        self.owner.finish_handoff(token, IDLE)
        self.assertEqual(self.owner.step(ready_ids=[job]), Action("START", job, 2))
        with self.assertRaises(ValueError):
            self.owner.acknowledge(job, 1, "PROGRESS", done=60)

    def test_dispatch_is_serialized_with_handoff_and_journal(self):
        self.owner.confirm_recovery()
        job = self.admit()
        entered, release, requesting = Event(), Event(), Event()
        def submit(action):
            self.assertEqual(decode(self.records[-1])[0].phase, "RUNNING")
            entered.set()
            return release.wait(5)
        self.adapter.submit = submit
        def fence():
            requesting.set()
            return self.owner.begin_handoff()
        with ThreadPoolExecutor(max_workers=2) as pool:
            step = pool.submit(self.owner.step, ready_ids=[job])
            try:
                self.assertTrue(entered.wait(5))
                transition = pool.submit(fence)
                self.assertTrue(requesting.wait(5))
                self.assertFalse(transition.done())
            finally:
                release.set()
            self.assertEqual(step.result(5), Action("START", job, 1))
            token = transition.result(5)
        self.assertFalse(self.owner.handoff_ready(token))
        self.adapter.submit = lambda a: True
        self.assertEqual(self.owner.step(), Action("PAUSE", job, 1))

    def test_uncertain_submission_requires_reconciliation(self):
        self.owner.confirm_recovery()
        job = self.admit()
        self.adapter.accept = False
        with self.assertRaises(RuntimeError):
            self.owner.step(ready_ids=[job])
        state = self.owner.snapshot()
        self.assertFalse(state["available"])
        self.assertEqual(state["jobs"][0]["phase"], "RECOVERING")
        token = self.owner.begin_handoff()
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                self.owner.step(ready_ids=[job])
        self.assertEqual(self.adapter.actions[-2:], [Action("RECONCILE", job, 2)] * 2)
        self.adapter.accept = True
        self.owner.step()
        self.owner.acknowledge(job, 2, "PAUSED", done=10)
        self.assertFalse(self.owner.handoff_ready(token))
        self.assertTrue(self.owner.confirm_recovery())
        self.assertTrue(self.owner.handoff_ready(token))
        self.owner.finish_handoff(token, IDLE)
        self.assertEqual(self.owner.step(ready_ids=[job]), Action("START", job, 3))

    def test_cancel_during_handoff_cannot_start_cleanup(self):
        job = self.start()
        token = self.owner.begin_handoff()
        self.owner.cancel(job)
        self.assertEqual(self.owner.step(ready_ids=[job]), Action("PAUSE", job, 1))
        self.owner.acknowledge(job, 1, "PAUSED", done=20)
        self.assertIsNone(self.owner.step(ready_ids=[job]))
        self.owner.finish_handoff(token, IDLE)
        self.assertIsNone(self.owner.step())
        self.assertEqual(self.owner.step(ready_ids=[job]), Action("CANCEL", job, 2))
        self.owner.acknowledge(job, 2, "CANCELLED", done=0)
        self.assertFalse(self.owner.snapshot()["jobs"][0]["can_cancel"])

    def test_unknown_and_missing_destination_block_start(self):
        self.owner.confirm_recovery()
        job = self.admit()
        self.owner.observe(Context("UNKNOWN", True, True))
        self.assertIsNone(self.owner.step(ready_ids=[job]))
        self.owner.observe(IDLE)
        self.assertIsNone(self.owner.step())
        self.owner.hold(job)
        self.assertIsNone(self.owner.step(ready_ids=[job]))
        self.owner.hold(job, False)
        self.assertEqual(self.owner.step(ready_ids=[job]), Action("START", job, 1))
        self.assertEqual(self.owner.step(), Action("PAUSE", job, 1))

    def test_journal_failure_never_submits(self):
        def fail(raw):
            raise OSError("fsync failed")
        queue = Queue(save=self.records.append)
        self.owner = Controller(queue, self.adapter)
        self.owner.observe(IDLE)
        self.owner.confirm_recovery()
        job = self.admit()
        queue._save = fail
        with self.assertRaises(OSError):
            self.owner.step(ready_ids=[job])
        self.assertEqual(self.adapter.actions, [])
        self.assertFalse(self.owner.snapshot()["available"])
        self.assertFalse(self.owner.handoff_ready(self.owner.begin_handoff()))

    def test_owner_lifetime_and_restart(self):
        with TemporaryDirectory() as directory:
            os.chmod(directory, 0o700)
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with open_controller(fd, self.adapter) as owner:
                    owner.confirm_recovery()
                    owner.observe(IDLE)
                    job = owner.enqueue_verified(PLAN, "USB-A")
                    owner.step(ready_ids=[job])
                    with self.assertRaises(BlockingIOError):
                        with open_controller(fd):
                            self.fail("duplicate owner")
                with self.assertRaises(RuntimeError):
                    owner.snapshot()
                with open_controller(fd, self.adapter) as recovered:
                    self.assertFalse(recovered.confirm_recovery())
                    recovered.observe(IDLE)
                    self.assertEqual(recovered.step(ready_ids=[job]), Action("RECONCILE", job, 2))
                    recovered.acknowledge(job, 2, "PAUSED", done=20)
                    self.assertIsNone(recovered.step(ready_ids=[job]))
                    self.assertTrue(recovered.confirm_recovery())
                    self.assertEqual(recovered.step(ready_ids=[job]), Action("START", job, 3))
            finally:
                os.close(fd)


    def test_slow_recovery_keeps_handoff_and_snapshot_responsive(self):
        entered, release = Event(), Event()
        self.owner.confirm_recovery()
        job = self.admit()
        def verify(jobs):
            entered.set()
            return release.wait(5)
        self.adapter.verify_recovery = verify
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = pool.submit(self.owner.confirm_recovery)
            try:
                self.assertTrue(entered.wait(5))
                token = pool.submit(self.owner.begin_handoff).result(1)
                self.assertFalse(self.owner.handoff_ready(token))
                self.assertFalse(self.owner.snapshot()["available"])
                self.assertIsNone(self.owner.step(ready_ids=[job]))
                self.assertFalse(self.owner.confirm_recovery())
                self.owner.hold(job)  # invalidate recovered snapshot
            finally:
                release.set()
            self.assertFalse(result.result(5))
        self.assertFalse(self.owner.handoff_ready(token))
        self.assertTrue(self.owner.confirm_recovery())
        self.assertTrue(self.owner.handoff_ready(token))

    def test_factory_uses_same_private_owner_and_revokes_store(self):
        from download_journal import open_queue
        from download_queue import Job
        with TemporaryDirectory() as root:
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            stores = []
            def factory(store):
                stores.append(store)
                return self.adapter
            try:
                with open_controller(fd, adapter_factory=factory) as owner:
                    self.assertTrue(owner.confirm_recovery())
                    with self.assertRaises(BlockingIOError), open_queue(fd):
                        pass
                job = Job("after-close", PLAN.library, PLAN.game, PLAN.revision, "USB-A", 100)
                with self.assertRaises(RuntimeError):
                    stores[0].open(job, PLAN, peak_bytes=100, reserve_bytes=0,
                                   internal_required_bytes=0)
            finally:
                os.close(fd)


if __name__ == "__main__":
    unittest.main()
