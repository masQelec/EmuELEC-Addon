import hashlib
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from download_journal import open_queue
from download_plan import Plan, Resource
from download_queue import Job
from path_trust import descriptor_mount


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.usb = root / "usb"
        self.state = root / "state"
        self.usb.mkdir()
        self.state.mkdir(mode=0o700)
        self.ufd = os.open(self.usb, os.O_RDONLY | os.O_DIRECTORY)
        self.sfd = os.open(self.state, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.ufd)
        self.addCleanup(os.close, self.sfd)
        self.mount = descriptor_mount(self.ufd)
        self.data = b"abcdefgh"
        self.plan = Plan("library", "game", "a"*64, "b"*64, "gba", "Game.gba",
                         (Resource("Game.gba", 8, hashlib.sha256(self.data).hexdigest()),))
        self.job = Job("transfer", "library", "game", "a"*64, "usb-A", 8)
        self.allowed = True

    def recover(self, store, job=None, plan=None, **options):
        return store.open(job or self.job, plan or self.plan, **(
            dict(peak_bytes=16, reserve_bytes=2, internal_required_bytes=1) | options))

    def stage(self, record, **options):
        return record.open_stage(self.ufd, self.mount, **(
            dict(usb_uuid="usb-A", revalidate=lambda: self.allowed) | options))

    def partial(self):
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                with rec.resource(stage, "Game.gba") as writer:
                    self.assertEqual(writer.append(0, b"abcd"), 4)
                return self.usb / stage.name / "Game.gba"

    def test_restart_tail_and_publish(self):
        path = self.partial()
        with path.open("ab") as stream:
            stream.write(b"XX")  # crash between USB write and checkpoint
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store, replace(self.job, done=4, epoch=1, phase="PAUSED"))
            self.assertEqual(rec.done, 4)
            self.assertEqual(rec.reservation_intent, (16, 2, 1))
            with self.stage(rec) as stage:
                with rec.resource(stage, "Game.gba") as writer:
                    self.assertEqual(path.read_bytes(), b"abcd")
                    self.assertEqual(writer.offset, 4)
                    self.assertEqual(writer.append(4, b"efgh"), 8)
                self.assertEqual(rec.done, 8)
                final = self.usb / stage.publish()
                self.assertEqual(final.read_bytes(), self.data)

    def test_corrupt_prefix_refused_without_truncating(self):
        path = self.partial()
        path.write_bytes(b"XbcdXX")
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                with self.assertRaises(ValueError), rec.resource(stage, "Game.gba"):
                    pass
        self.assertEqual(path.read_bytes(), b"XbcdXX")

    def test_identity_change_and_symlink_refused(self):
        path = self.partial()
        path.rename(path.with_suffix(".old"))
        path.symlink_to(path.with_suffix(".old"))
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                with self.assertRaises(OSError), rec.resource(stage, "Game.gba"):
                    pass

    def test_wrong_volume_plan_and_reservation(self):
        self.partial()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            with self.assertRaises(ValueError):
                self.recover(store, plan=replace(self.plan, manifest_sha256="c"*64))
            with self.assertRaises(ValueError):
                self.recover(store, peak_bytes=17)
            rec = self.recover(store)
            with self.assertRaises(PermissionError), self.stage(rec, usb_uuid="usb-B"):
                pass
            with self.assertRaises(RuntimeError):
                self.recover(store)

    def test_bad_block_no_ack_and_revoked_lease(self):
        path = self.partial()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                with rec.resource(stage, "Game.gba") as writer:
                    with self.assertRaises(ValueError):
                        writer.append(0, b"efgh")
                    with self.assertRaises(ValueError):
                        writer.append(4, b"xxxx")
                self.assertEqual(rec.done, 4)
                with rec.resource(stage, "Game.gba") as writer:
                    self.allowed = False
                    with self.assertRaises(PermissionError):
                        writer.append(4, b"efgh")
        self.assertEqual(path.read_bytes(), b"abcd")

    def test_journal_failure_leaves_unacknowledged_tail(self):
        path = self.partial()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                with rec.resource(stage, "Game.gba") as writer:
                    with patch("download_journal._write", side_effect=OSError("disk full")):
                        with self.assertRaises(OSError):
                            writer.append(4, b"efgh")
                    self.assertEqual(rec.done, 4)
                    with self.assertRaises(RuntimeError):
                        writer.append(4, b"efgh")
        self.assertEqual(path.read_bytes(), self.data)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage, rec.resource(stage, "Game.gba") as writer:
                self.assertEqual(writer.offset, 4)
                self.assertEqual(writer.append(4, b"efgh"), 8)

    def test_missing_dispatched_record_and_closed_owner(self):
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            with self.assertRaises(ValueError):
                self.recover(store, replace(self.job, phase="PAUSED", epoch=1))
            rec = self.recover(store)
        with self.assertRaises(RuntimeError), self.stage(rec):
            pass

    def test_replaced_stage_and_changed_layout(self):
        path = self.partial()
        original = path.parent
        original.rename(self.usb / "old")
        original.mkdir()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.assertRaises(PermissionError), self.stage(rec):
                pass
        original.rmdir()
        (self.usb / "old").rename(original)
        (self.usb / "roms").mkdir()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.assertRaises(PermissionError), self.stage(rec):
                pass

    def test_retry_after_receipt_before_rename(self):
        self.partial()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                with rec.resource(stage, "Game.gba") as writer:
                    writer.append(4, b"efgh")
                with patch("download_install._rename_noreplace", side_effect=OSError("interrupted")):
                    with self.assertRaises(OSError):
                        stage.publish()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                self.assertEqual((self.usb / stage.publish()).read_bytes(), self.data)

    def test_queue_cannot_credit_uncommitted_bytes(self):
        self.partial()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            with self.assertRaises(ValueError):
                self.recover(store, replace(self.job, done=5, epoch=1, phase="PAUSED"))

    def test_restore_only_verified_remaining_peak_and_margin(self):
        from download_reservations import Reservations
        from download_storage import Volume

        path = self.partial()
        path.write_bytes(b"abcdXX")  # uncommitted tail is not credited or truncated
        ledger = Reservations()
        volume = Volume("usb-A", self.usb, self.mount, "ext4", 100, 86, 14, False)
        internal = Volume("internal", self.state, self.mount, "ext4", 100, 90, 10, False)
        snapshot = {"usb": (volume,), "internal": internal}
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            self.assertEqual(ledger.restore(rec, self.ufd, observe=lambda: snapshot,
                                            revalidate=lambda: True), "RESERVED")
            self.assertEqual(path.read_bytes(), b"abcdXX")
            self.assertEqual(ledger.revalidate("transfer", observe=lambda: snapshot,
                                                remaining_bytes=12, internal_remaining_bytes=1),
                             "RESERVED")
            self.assertEqual(ledger.revalidate("transfer", observe=lambda: snapshot,
                                                remaining_bytes=13, internal_remaining_bytes=1),
                             "INVALID_PEAK_SIZE")
            self.assertEqual(ledger.reserve("other", "usb-A", observe=lambda: snapshot,
                                            file_sizes=[3], peak_bytes=3, reserve_bytes=0,
                                            internal_required_bytes=0), "INSUFFICIENT_SPACE")

    def test_restore_corruption_fails_without_reservation(self):
        from download_reservations import Reservations
        from download_storage import Volume
        path = self.partial()
        path.write_bytes(b"Xbcd")
        ledger = Reservations()
        snapshot = {"usb": (Volume("usb-A", self.usb, self.mount, "ext4", 100, 0, 100, False),),
                    "internal": Volume("internal", self.state, self.mount, "ext4", 100, 0, 100, False)}
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.assertRaises(ValueError):
                ledger.restore(rec, self.ufd, observe=lambda: snapshot, revalidate=lambda: True)
        self.assertFalse(ledger.release("transfer"))
        self.assertEqual(path.read_bytes(), b"Xbcd")

    def test_restore_reobserves_mount_and_free_space(self):
        from download_reservations import Reservations
        from download_storage import Volume
        self.partial()
        volume = Volume("usb-A", self.usb, self.mount, "ext4", 100, 0, 100, False)
        internal = Volume("internal", self.state, self.mount, "ext4", 100, 0, 100, False)
        for changed, expected in ((replace(volume, mount_id=self.mount+1), "VOLUME_CHANGED"),
                                  (replace(volume, used=90, free=10), "INSUFFICIENT_SPACE"),
                                  (replace(volume, readonly=True), "READ_ONLY")):
            with self.subTest(expected=expected), open_queue(self.sfd, with_recovery=True) as (_, store):
                ledger = Reservations()
                rec = self.recover(store)
                samples = iter((volume, changed))
                self.assertEqual(ledger.restore(rec, self.ufd,
                    observe=lambda: {"usb": (next(samples),), "internal": internal},
                    revalidate=lambda: True), expected)
                self.assertFalse(ledger.release("transfer"))

    def test_restore_queued_no_stage_created(self):
        from download_reservations import Reservations
        from download_storage import Volume
        volume = Volume("usb-A", self.usb, self.mount, "ext4", 100, 82, 18, False)
        internal = Volume("internal", self.state, self.mount, "ext4", 100, 0, 100, False)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            ledger = Reservations()
            self.assertEqual(ledger.restore(rec, self.ufd,
                observe=lambda: {"usb": (volume,), "internal": internal},
                revalidate=lambda: True), "RESERVED")
            self.assertEqual(list(self.usb.iterdir()), [])

    def test_worker_stop_between_reads_and_resume(self):
        from download_worker import run
        from download_recovery import BLOCK
        data = b"x"*BLOCK + b"last"
        p = replace(self.plan, files=(Resource("Game.gba", len(data), hashlib.sha256(data).hexdigest()),))
        j = replace(self.job, total=len(data))
        stopped = False
        reads = []
        events = []
        def read(path, offset, length):
            reads.append((path, offset, length))
            return data[offset:offset+length]
        def progress(done):
            nonlocal stopped
            events.append(done)
            stopped = True
        options = dict(usb_uuid="usb-A", revalidate=lambda: True, read=read, stop=lambda: stopped)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store, j, p, peak_bytes=len(data))
            result = run(rec, self.ufd, self.mount, progress=progress, **options)
            self.assertEqual((result.outcome, result.done), ("LOCAL_STOPPED", BLOCK))
            self.assertEqual(events, [BLOCK])
            self.assertFalse((self.usb / "emulators").exists())
        stopped = False
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store, j, p, peak_bytes=len(data))
            result = run(rec, self.ufd, self.mount, **options)
            self.assertEqual((result.outcome, result.done), ("LOCAL_PUBLISHED", len(data)))
            self.assertEqual((self.usb / result.entrypoint).read_bytes(), data)
        self.assertEqual(reads, [("Game.gba", 0, BLOCK), ("Game.gba", BLOCK, 4)])

    def test_worker_discards_read_when_stop_requested(self):
        from download_worker import run
        stopped = False
        def read(path, offset, length):
            nonlocal stopped
            stopped = True
            return self.data
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            result = run(rec, self.ufd, self.mount, usb_uuid="usb-A", revalidate=lambda: True,
                         read=read, stop=lambda: stopped)
            self.assertEqual((result.outcome, result.done, rec.done), ("LOCAL_STOPPED", 0, 0))
            self.assertEqual(next(self.usb.glob(".masqelec-download-*/Game.gba")).read_bytes(), b"")

    def test_worker_short_block_leaves_hidden_stage(self):
        from download_worker import run
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.assertRaises(ValueError):
                run(rec, self.ufd, self.mount, usb_uuid="usb-A", revalidate=lambda: True,
                    read=lambda *args: b"bad", stop=lambda: False)
            self.assertEqual(rec.done, 0)
            self.assertFalse((self.usb / "emulators").exists())

    def test_worker_reconciles_rename_without_ack(self):
        from download_worker import run
        from download_install import _rename_noreplace
        options = dict(usb_uuid="usb-A", revalidate=lambda: True,
                       read=lambda *args: self.data, stop=lambda: False)
        def lost(*args):
            _rename_noreplace(*args)
            raise OSError("lost outcome after rename")
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with patch("download_install._rename_noreplace", side_effect=lost), self.assertRaises(OSError):
                run(rec, self.ufd, self.mount, **options)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            def unexpected(*args):
                self.fail("Published data must not be downloaded twice")
            result = run(rec, self.ufd, self.mount, **(options | {"read": unexpected}))
            self.assertEqual(result.outcome, "LOCAL_PUBLISHED")
            self.assertEqual((self.usb / result.entrypoint).read_bytes(), self.data)
            # A matching copied receipt and contents cannot prove ownership.
            import shutil
            final = (self.usb / result.entrypoint).parent
            old = final.with_name("old")
            final.rename(old)
            shutil.copytree(old, final)
            with self.assertRaises(PermissionError):
                run(rec, self.ufd, self.mount, **options)

    def test_published_catalog_delta_matches_manual_identity(self):
        from download_worker import run
        from download_catalog import inspect, merge
        from library import Entry, combine
        from storage import Source
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            result = run(rec, self.ufd, self.mount, usb_uuid="usb-A", revalidate=lambda: True,
                         read=lambda *args: self.data, stop=lambda: False)
            source = Source("usb-usb-A", self.usb/"emulators/roms", False,
                            self.usb/"emulators", self.usb, self.mount)
            delta = inspect(rec, source, self.ufd, revalidate=lambda: True)
            self.assertEqual(delta.entry, combine((source,))[0])
            self.assertEqual(delta.entry.path, self.usb/result.entrypoint)
            remote = Entry(delta.remote_key, "gba", "Cloud title", "cloud",
                           self.state/"game.cloud", "REMOTE_READ", True,
                           (("desc", "Editorial"), ("favorite", "true")))
            rows, alias = merge((remote,), delta)
            self.assertEqual(len(rows), 2)
            self.assertEqual(alias, {})
            rows, alias = merge((remote,), delta, authenticated_revision=self.plan.revision)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].key, delta.entry.key)
            self.assertEqual(rows[0].metadata, (("desc", "Editorial"),))
            self.assertEqual(alias, {remote.key: delta.entry.key})
            old = replace(delta.entry, title="Personal", metadata=(("favorite", "true"),))
            rows, _ = merge((remote, old), delta, authenticated_revision=self.plan.revision)
            self.assertEqual(rows[0].title, "Personal")
            self.assertEqual(dict(rows[0].metadata)["favorite"], "true")

    def test_catalog_delta_refuses_unpublished_or_wrong_source(self):
        from download_catalog import inspect
        from storage import Source
        self.partial()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            source = Source("usb-usb-A", self.usb/"roms", False, None, self.usb, self.mount)
            with self.assertRaises(ValueError):
                inspect(rec, source, self.ufd, revalidate=lambda: True)
            with self.assertRaises(PermissionError):
                inspect(rec, replace(source, identity="usb-other"), self.ufd, revalidate=lambda: True)

    def test_cleanup_retries_after_unlink_before_directory_removal(self):
        path = self.partial()
        sibling = self.usb/"manual.gba"
        sibling.write_bytes(b"manual")
        options = dict(usb_uuid="usb-A", revalidate=lambda: True)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with patch("download_recovery.os.rmdir", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    rec.cleanup(self.ufd, self.mount, **options)
            self.assertFalse(path.exists())
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            self.assertEqual(rec.cleanup(self.ufd, self.mount, **options), "LOCAL_CLEANED")
            self.assertEqual(rec.cleanup(self.ufd, self.mount, **options), "LOCAL_CLEANED")
            self.assertFalse(path.parent.exists())
            with self.assertRaises(PermissionError), self.stage(rec):
                pass
        self.assertEqual(sibling.read_bytes(), b"manual")

    def test_cleanup_refuses_unknown_files_and_published_game(self):
        path = self.partial()
        unknown = path.parent/"unknown"
        unknown.write_bytes(b"keep")
        options = dict(usb_uuid="usb-A", revalidate=lambda: True)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.assertRaises(ValueError):
                rec.cleanup(self.ufd, self.mount, **options)
            self.assertEqual(path.read_bytes(), b"abcd")
            self.assertEqual(unknown.read_bytes(), b"keep")
            unknown.unlink()
            with self.stage(rec) as stage:
                with rec.resource(stage, "Game.gba") as writer:
                    writer.append(4, b"efgh")
                final = self.usb/stage.publish()
            with self.assertRaises(PermissionError):
                rec.cleanup(self.ufd, self.mount, **options)
            self.assertEqual(final.read_bytes(), self.data)

    def test_cleanup_exact_receipt_before_rename(self):
        path = self.partial()
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            rec = self.recover(store)
            with self.stage(rec) as stage:
                with rec.resource(stage, "Game.gba") as writer:
                    writer.append(4, b"efgh")
                with patch("download_install._rename_noreplace", side_effect=OSError("interrupted")):
                    with self.assertRaises(OSError):
                        stage.publish()
            self.assertEqual(rec.cleanup(self.ufd, self.mount, usb_uuid="usb-A",
                                         revalidate=lambda: True), "LOCAL_CLEANED")
            self.assertFalse(path.parent.exists())
