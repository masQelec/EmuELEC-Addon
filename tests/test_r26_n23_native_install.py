"""Exercise the existing USB staging, journal and worker with native data trees."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import unittest
from unittest.mock import patch

from download_install import Stage, verify_published, STAGE_PREFIX
from download_journal import open_queue
from download_plan import NativePlan, NativeResource, Plan, Resource, native_canonical
from download_queue import Job
from download_recovery import BLOCK
from download_storage import native_capacity
from download_worker import run
from native_registry import GALAXY_ID, native_identity
from native_cloud_catalog import sha, LIBRARY
from path_trust import descriptor_mount
from test_r26_n23_native_catalog import inventory, MARKER, VARIANT


def make_plan(files, dirs):
    rows = inventory(files, dirs)
    return NativePlan(LIBRARY, native_identity(GALAXY_ID, VARIANT), sha(native_canonical(rows)),
                      "b"*64, "ports", "gamedata/.prepared",
                      tuple(NativeResource(path, len(data), sha(data)) for path, data in sorted(files.items())),
                      GALAXY_ID, VARIANT, tuple(sorted(dirs)))


class NativeInstall(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.usb = self.root / "usb"
        self.state = self.root / "state"
        self.usb.mkdir()
        self.state.mkdir(mode=0o700)
        self.ufd = os.open(self.usb, os.O_RDONLY | os.O_DIRECTORY)
        self.sfd = os.open(self.state, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.ufd)
        self.addCleanup(os.close, self.sfd)
        self.mount = descriptor_mount(self.ufd)
        self.files = {"embedded/zero.bin": b"", "gamedata/.prepared": MARKER,
                      "gamedata/sub/data.bin": b"x" * (BLOCK+3)}
        self.dirs = ("gamedata", "embedded", "gamedata/sub", "embedded/empty")
        self.plan = make_plan(self.files, self.dirs)
        self.job = Job("transfer", LIBRARY, self.plan.game, self.plan.revision, "usb-A",
                       sum(f.size for f in self.plan.files))
        self.options = dict(usb_uuid="usb-A", revalidate=lambda: True)
        self.final = self.usb / "emulators/roms/ports/smg"

    def recover(self, store, job=None, plan=None):
        return store.open(job or self.job, plan or self.plan, peak_bytes=self.job.total+2**20,
                          reserve_bytes=2**20, internal_required_bytes=2**20)

    def read(self, path, offset, length):
        self.assertGreater(length, 0)  # zero-length files never call the transport
        return self.files[path][offset:offset+length]

    def worker(self, record, read=None, stop=lambda: False, progress=lambda _: None):
        return run(record, self.ufd, self.mount, read=read or self.read, stop=stop,
                   progress=progress, **self.options)

    def test_worker_pause_restart_resume_and_atomic_publication(self):
        stop = False
        def progress(done):
            nonlocal stop
            stop = done >= len(MARKER)+BLOCK
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            result = self.worker(self.recover(store), stop=lambda: stop, progress=progress)
            self.assertEqual(result.outcome, "LOCAL_STOPPED")
            self.assertFalse(self.final.exists())
            self.assertEqual(result.done, len(MARKER)+BLOCK)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            resumed = self.recover(store, replace(self.job, done=result.done, epoch=1, phase="PAUSED"))
            calls = []
            def read(path, offset, length):
                calls.append((path, offset, length))
                return self.read(path, offset, length)
            complete = self.worker(resumed, read=read)
            self.assertEqual(complete.outcome, "LOCAL_PUBLISHED")
            self.assertEqual(complete.done, self.job.total)
            self.assertEqual(calls, [("gamedata/sub/data.bin", BLOCK, 3)])
            self.assertEqual((self.final / "embedded/zero.bin").stat().st_size, 0)
            self.assertTrue((self.final / "embedded/empty").is_dir())
            self.assertEqual((self.final / "gamedata/.prepared").read_bytes(), MARKER)
            self.assertEqual(verify_published(self.ufd, self.mount, self.plan, revalidate=lambda: True),
                             complete.entrypoint)
            self.assertEqual(resumed.reconcile_publication(self.ufd, self.mount, **self.options),
                             complete.entrypoint)

    def test_cancel_removes_only_hidden_owned_tree_including_empty_dirs(self):
        unrelated = self.usb / "preserve.txt"
        unrelated.write_bytes(b"preserve")
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            record = self.recover(store)
            with record.open_stage(self.ufd, self.mount, **self.options) as stage:
                stage.prepare_directories()
                with record.resource(stage, "embedded/zero.bin"):
                    pass
                stage_path = self.usb / stage.name
                self.assertTrue((stage_path / "embedded/empty").exists())
            self.assertEqual(record.cleanup(self.ufd, self.mount, **self.options), "LOCAL_CLEANED")
            self.assertFalse(stage_path.exists())
        self.assertEqual(unrelated.read_bytes(), b"preserve")
        self.assertFalse(self.final.exists())

    def test_final_hash_failure_and_missing_dir_never_publish(self):
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            record = self.recover(store)
            def bad(path, offset, length):
                data = self.read(path, offset, length)
                return b"y" * length if path.endswith("data.bin") and offset else data
            with self.assertRaises(ValueError):
                self.worker(record, read=bad)
            self.assertFalse(self.final.exists())
        # Independent stage verification of exact declared empty directories.
        from io import BytesIO
        with Stage(self.ufd, self.mount, self.plan, revalidate=lambda: True) as stage:
            for path, data in self.files.items():
                stage.write(path, BytesIO(data))
            with self.assertRaises(ValueError):
                stage.publish()
            stage.prepare_directories()
            stage.verify()

    def test_existing_port_never_overwritten(self):
        self.final.mkdir(parents=True)
        sentinel = self.final / "keep"
        sentinel.write_bytes(b"manual port")
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            with self.assertRaises(FileExistsError):
                self.worker(self.recover(store))
        self.assertEqual(sentinel.read_bytes(), b"manual port")

    def test_marker_semantics_checked_even_if_hash_matches(self):
        files = dict(self.files, **{"gamedata/.prepared": b"RMGP01 revision 0, setup 1\n"})
        plan = make_plan(files, self.dirs)
        from io import BytesIO
        with Stage(self.ufd, self.mount, plan, revalidate=lambda: True) as stage:
            stage.prepare_directories()
            for path, data in files.items():
                stage.write(path, BytesIO(data))
            with self.assertRaises(ValueError):
                stage.publish()
        self.assertFalse(self.final.exists())

    def test_full_size_tree_count_with_synthetic_data_and_durable_checkpoints(self):
        self.dirs = ("gamedata", "embedded", *(f"gamedata/d{i:02}" for i in range(77)))
        # A large number of real filesystem entries, including zero-length
        # members, but only synthetic bytes. No multi-GB test fixture needed.
        self.files = {f"gamedata/d{i%77:02}/f{i:04}.arc": (b"" if i % 2 else b"x")
                      for i in range(2374)}
        self.files.update({"gamedata/.prepared": MARKER, "embedded/zero": b""})
        self.plan = make_plan(self.files, self.dirs)
        self.job = replace(self.job, revision=self.plan.revision, total=sum(map(len, self.files.values())))
        self.assertEqual((len(self.plan.files), len(self.plan.directories)), (2376, 79))
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            record = self.recover(store)
            result = self.worker(record)
            self.assertEqual(result.outcome, "LOCAL_PUBLISHED")
            self.assertEqual(result.done, self.job.total)
        with open_queue(self.sfd, with_recovery=True) as (_, store):
            record = self.recover(store, replace(self.job, phase="PAUSED", epoch=1, done=self.job.total))
            self.assertEqual(record.reconcile_publication(self.ufd, self.mount, **self.options), result.entrypoint)
        self.assertEqual(sum(p.is_file() for p in (self.final / "gamedata").rglob("*")), 2375)

    def test_native_preflight_regular_rom_limits_unchanged(self):
        from download_storage import Volume
        volume = Volume("usb-A", self.usb, self.mount, "ext4", 2**40, 0, 2**40, False)
        info = SimpleNamespace(f_flag=0, f_frsize=4096, f_bsize=4096, f_favail=10000, f_bavail=1000000)
        needed, nodes, status = native_capacity(self.plan, volume, info)
        self.assertEqual(status, "PREFLIGHT_OK")
        self.assertGreater(needed, self.job.total)
        self.assertGreater(nodes, len(self.files))
        self.assertEqual(native_capacity(self.plan, replace(volume, filesystem="vfat"), info)[2],
                         "NATIVE_REQUIRES_EXT4")
        info.f_favail = nodes-1
        self.assertEqual(native_capacity(self.plan, volume, info)[2], "INSUFFICIENT_INODES")
        info.f_favail, info.f_bavail = nodes, 1
        self.assertEqual(native_capacity(self.plan, volume, info)[2], "INSUFFICIENT_SPACE")
        with self.assertRaises(ValueError):
            Resource("file", 0, sha(b""))
        with self.assertRaises(ValueError):
            Plan(self.plan.library, self.plan.game, self.plan.revision, self.plan.manifest_sha256,
                 "gba", self.plan.entrypoint, self.plan.files)
