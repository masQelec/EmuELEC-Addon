import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from download_journal import JOURNAL, LOCK, open_queue
from download_queue import Action, Context, Job


class JournalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)

    def test_persistent_restart_and_single_owner(self):
        with open_queue(self.fd) as queue:
            queue.enqueue(Job("T", "library", "game", "b"*64, "USB", 50))
            self.assertEqual(queue.next_action(Context("CATALOG", True, True),
                                               ready_ids={"T"}), Action("START", "T", 1))
            self.assertEqual((self.root / JOURNAL).stat().st_mode & 0o777, 0o600)
            with self.assertRaises(BlockingIOError):
                with open_queue(self.fd):
                    self.fail("Two owners")
        with open_queue(self.fd) as queue:
            self.assertEqual(queue.next_action(Context("KODI", True, True),
                                               ready_ids={"T"}), Action("RECONCILE", "T", 2))
            queue.acknowledge("T", 2, "PAUSED", done=15)
        with open_queue(self.fd) as queue:
            self.assertEqual(queue.snapshot()[0].done, 15)
            self.assertTrue(queue.handoff_ready())
        with self.assertRaises(RuntimeError):
            queue.hold("T")

    def test_corrupt_journal_preserved(self):
        journal = self.root / JOURNAL
        journal.write_bytes(b"bad")
        journal.chmod(0o600)
        with self.assertRaises(ValueError):
            with open_queue(self.fd):
                self.fail("Corrupt journal accepted")
        self.assertEqual(journal.read_bytes(), b"bad")

    def test_symlink_journal_or_lock_rejected(self):
        target = self.root / "unrelated"
        target.write_bytes(b"untouched")
        target.chmod(0o600)
        for name in (JOURNAL, LOCK):
            path = self.root / name
            path.unlink(missing_ok=True)
            path.symlink_to(target)
            with self.assertRaises(OSError):
                with open_queue(self.fd):
                    self.fail("Symlink accepted")
            path.unlink()
        self.assertEqual(target.read_bytes(), b"untouched")

    def test_hardlinked_journal_rejected(self):
        target = self.root / "unrelated"
        target.write_bytes(b"untouched")
        target.chmod(0o600)
        os.link(target, self.root / JOURNAL)
        with self.assertRaises(PermissionError):
            with open_queue(self.fd):
                self.fail("Hard link accepted")

    def test_public_directory_rejected(self):
        self.root.chmod(0o755)
        with self.assertRaises(PermissionError):
            with open_queue(self.fd):
                self.fail("Public directory accepted")
