from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import unittest

from download_queue import Action, Context, Job, Queue, decode, encode

CATALOG = Context("CATALOG", True, True)
KODI = Context("KODI", True, True)


def job(name, usb="USB-A"):
    return Job(name, "library", "game-" + name, "a" * 64, usb, 100)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.queue = Queue(save=self.journal.append)
        self.queue.enqueue(job("A"))
        self.queue.enqueue(job("B", "USB-B"))

    def step(self, context=CATALOG, ready=("A", "B")):
        return self.queue.next_action(context, ready_ids=ready)

    def test_fifo_single_worker_and_kodi(self):
        self.assertEqual(self.step(KODI), Action("START", "A", 1))
        self.assertIsNone(self.step())
        self.queue.acknowledge("A", 1, "PROGRESS", done=100)
        self.assertEqual(self.queue.snapshot()[0].phase, "RUNNING")
        self.assertFalse(self.queue.handoff_ready())
        self.queue.acknowledge("A", 1, "COMPLETE", done=100)
        self.assertEqual(self.step(), Action("START", "B", 1))

    def test_game_priority_and_ack_barrier(self):
        self.step()
        for mode in ("USB_GAME", "CLOUD_GAME", "NATIVE_GAME", "TRANSITION", "UNKNOWN"):
            self.assertEqual(Context(mode, True, True).reason(), "GAME_OR_TRANSITION")
        playing = Context("CLOUD_GAME", True, True)
        self.assertEqual(self.step(playing), Action("PAUSE", "A", 1))
        self.assertFalse(self.queue.handoff_ready())
        self.assertIsNone(self.step())
        self.queue.acknowledge("A", 1, "PAUSED", done=40)
        self.assertTrue(self.queue.handoff_ready())
        self.assertIsNone(self.step(playing))
        self.assertEqual(self.step(), Action("START", "A", 2))
        with self.assertRaises(ValueError):
            self.queue.acknowledge("A", 1, "PROGRESS", done=50)
        self.assertEqual(self.queue.snapshot()[0].done, 40)

    def test_disconnected_volume_not_substituted(self):
        self.assertEqual(self.step(ready=("B",)), Action("START", "B", 1))
        self.assertEqual(self.queue.snapshot()[0].usb_uuid, "USB-A")
        self.assertEqual(self.step(ready=("A",)), Action("PAUSE", "B", 1))
        self.assertIsNone(self.step())
        self.queue.acknowledge("B", 1, "PAUSED", done=10)
        self.assertIsNone(self.step(ready=("A",)))
        self.assertEqual(self.step(), Action("START", "B", 2))

    def test_network_and_pressure(self):
        self.assertIsNone(self.step(Context("CATALOG", False, True)))
        self.assertIsNone(self.step(Context("KODI", True, False)))
        self.step()
        self.assertEqual(self.step(Context("KODI", True, False)), Action("PAUSE", "A", 1))

    def test_manual_hold_survives_reload(self):
        self.queue.hold("A")
        self.queue = Queue(save=self.journal.append, raw=self.journal[-1])
        self.assertEqual(self.step(), Action("START", "B", 1))
        self.queue.acknowledge("B", 1, "COMPLETE", done=100)
        self.assertIsNone(self.step())
        self.queue.hold("A", False)
        self.assertEqual(self.step(), Action("START", "A", 1))

    def test_active_manual_hold(self):
        self.step()
        self.queue.hold("A")
        self.assertEqual(self.step(), Action("PAUSE", "A", 1))
        self.queue.acknowledge("A", 1, "PAUSED", done=35)
        self.assertIsNone(self.step())
        self.queue.hold("A", False)
        self.assertEqual(self.step(), Action("START", "A", 2))

    def test_cancel_during_game_defers_cleanup(self):
        self.step()
        self.queue.cancel("A")
        playing = Context("USB_GAME", True, True)
        self.assertEqual(self.step(playing), Action("PAUSE", "A", 1))
        self.queue.acknowledge("A", 1, "PAUSED", done=20)
        self.assertIsNone(self.step(playing))
        self.assertEqual(self.step(), Action("CANCEL", "A", 2))
        self.assertIsNone(self.step())
        with self.assertRaises(ValueError):
            self.queue.acknowledge("A", 2, "CANCELLED", done=20)
        self.queue.acknowledge("A", 2, "CANCELLED", done=0)
        self.assertEqual(self.step(), Action("START", "B", 1))

    def test_queued_cancel_is_not_started(self):
        self.queue.cancel("A")
        self.assertEqual(self.step(), Action("CANCEL", "A", 1))
        self.queue.acknowledge("A", 1, "CANCELLED", done=0)
        self.queue.forget("A")
        self.assertEqual([j.transfer_id for j in self.queue.snapshot()], ["B"])

    def test_restart_requires_reconciliation_no_mutation_replay(self):
        self.step()
        self.queue.acknowledge("A", 1, "PROGRESS", done=50)
        self.queue = Queue(save=self.journal.append, raw=self.journal[-1])
        self.assertEqual(self.step(), Action("RECONCILE", "A", 2))
        self.assertFalse(self.queue.handoff_ready())
        with self.assertRaises(ValueError):
            self.queue.acknowledge("A", 1, "PAUSED", done=50)
        self.queue.acknowledge("A", 2, "PAUSED", done=45)
        self.assertEqual(self.step(), Action("START", "A", 3))

    def test_uncertain_completion_reconciled(self):
        self.step()
        self.queue.uncertain("A", 1)
        self.assertEqual(self.step(), Action("RECONCILE", "A", 2))
        self.queue.acknowledge("A", 2, "COMPLETE", done=100)
        self.assertEqual(self.step(), Action("START", "B", 1))

    def test_progress_invalid_or_unverified_completion(self):
        self.step()
        self.queue.acknowledge("A", 1, "PROGRESS", done=30)
        for outcome, done in (("PROGRESS", 29), ("PROGRESS", 101),
                              ("COMPLETE", 99), ("CANCELLED", 0), ("FAILED", 20)):
            with self.assertRaises(ValueError):
                self.queue.acknowledge("A", 1, outcome, done=done)
        self.assertEqual(self.queue.snapshot()[0].done, 30)

    def test_duplicate_and_invalid_ids(self):
        with self.assertRaises(ValueError):
            self.queue.enqueue(job("A"))
        with self.assertRaises(ValueError):
            self.queue.enqueue(replace(job("A"), transfer_id="other"))
        with self.assertRaises(ValueError):
            job("../bad")
        with self.assertRaises(ValueError):
            job("C", "internal")

    def test_concurrent_dispatch_is_single(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            actions = list(pool.map(lambda _: self.step(), range(16)))
        self.assertEqual([a for a in actions if a], [Action("START", "A", 1)])

    def test_journal_failure_poisoned_no_dispatch(self):
        saved = self.journal[-1]
        def fail(raw):
            raise OSError("fsync failed")
        self.queue = Queue(save=fail, raw=saved)
        with self.assertRaises(OSError):
            self.step()
        self.assertFalse(self.queue.handoff_ready())
        with self.assertRaises(RuntimeError):
            self.step()
        self.assertEqual(self.queue.snapshot()[0].phase, "QUEUED")

    def test_bad_journal(self):
        raw = encode(self.queue.snapshot())
        self.assertEqual(decode(raw), self.queue.snapshot())
        value = json.loads(raw)
        value["jobs"][0].pop("epoch")
        with self.assertRaises(ValueError):
            decode(json.dumps(value).encode())
        with self.assertRaises(ValueError):
            decode(b'{"schema":1,"schema":1,"jobs":[]}')
        with self.assertRaises(ValueError):
            encode((replace(job("A"), phase="RUNNING", epoch=1),
                    replace(job("B"), phase="RUNNING", epoch=1)))

    def test_cancel_racing_verified_commit_does_not_remove_game(self):
        self.step()
        self.queue.cancel("A")
        self.assertEqual(self.step(), Action("CANCEL", "A", 1))
        self.queue.acknowledge("A", 1, "COMPLETE", done=100)
        self.queue.forget("A")
        self.assertEqual(self.step(), Action("START", "B", 1))
