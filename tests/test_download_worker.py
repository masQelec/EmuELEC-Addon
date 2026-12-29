from threading import Event
import time
import unittest

from download_worker import LocalResult, WorkerSlot


class SlotTests(unittest.TestCase):
    def collect(self, slot):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            value = slot.collect()
            if value is not None:
                return value
            time.sleep(.005)
        self.fail("Worker did not exit")

    def test_stop_not_ack_until_inflight_operation_returns(self):
        slot = WorkerSlot()
        entered, finish = Event(), Event()
        def task(stop):
            entered.set()
            if not finish.wait(2):
                raise TimeoutError()
            return LocalResult("LOCAL_STOPPED" if stop() else "LOCAL_PUBLISHED", 0)
        self.assertTrue(slot.start("transfer", 1, task))
        try:
            self.assertTrue(entered.wait(2))
            self.assertFalse(slot.request_stop("transfer", 2))
            self.assertTrue(slot.request_stop("transfer", 1))
            self.assertIsNone(slot.collect())
            self.assertFalse(slot.available())
            self.assertFalse(slot.start("other", 1, task))
        finally:
            finish.set()
        observation = self.collect(slot)
        self.assertEqual((observation.transfer_id, observation.epoch), ("transfer", 1))
        self.assertEqual(observation.result.outcome, "LOCAL_STOPPED")
        self.assertIsNone(observation.error)
        self.assertTrue(slot.available())
        self.assertFalse(slot.request_stop("transfer", 1))
        self.assertTrue(slot.start("transfer", 2, lambda _: LocalResult("LOCAL_STOPPED", 0)))
        self.assertEqual(self.collect(slot).epoch, 2)

    def test_error_never_becomes_terminal_ack(self):
        slot = WorkerSlot()
        def task(stop):
            raise OSError("private path")
        self.assertTrue(slot.start("transfer", 1, task))
        observation = self.collect(slot)
        self.assertIsNone(observation.result)
        self.assertEqual(observation.error, "OSError")
        self.assertTrue(slot.available())
