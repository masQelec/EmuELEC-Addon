from dataclasses import replace
import errno
import hashlib
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from download_install import Stage, STAGE_PREFIX
from download_plan import Plan, Resource, RECEIPT, relative_parts
from library import combine
from path_trust import descriptor_mount
from storage import Source


def plan(system="gba", entry="Game.gba", files=None):
    files = {entry: b"resource"} if files is None else files
    return Plan("library", "gc-game", "a"*64, "b"*64, system, entry,
                tuple(Resource(name, len(data), hashlib.sha256(data).hexdigest())
                      for name, data in files.items()))


class PlanTests(unittest.TestCase):
    def test_paths_and_aliases(self):
        for name in ("/a", "../a", "a//b", "a/../b", ".hidden", "a/.",
                     "a\\b", "a:b", "a%2fb", "a.", "a ", "CON.txt", "a\0b",
                     "e\u0301.gba"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                relative_parts(name)
        for files in ({"Game.cue": b"x", "DATA.bin": b"x", "data.bin": b"x"},
                      {"Game.cue": b"x", "track.bin/a.bin": b"x", "track.bin": b"x"},
                      {"Game.cue": b"x", "Folder/a.bin": b"x", "folder/b.bin": b"x"}):
            with self.assertRaises(ValueError):
                plan("psx", "Game.cue", files)
        self.assertEqual(relative_parts("Disco 1/Pista 1.bin"), ("Disco 1", "Pista 1.bin"))

    def test_block_executables_and_incomplete_manifest(self):
        for system, entry, files in (
            ("ports", "game.native", {"game.native": b"x"}),
            ("mame", "game.zip", {"game.zip": b"x"}),
            ("gba", "game.gba", {"game.gba": b"x", "script.sh": b"x"}),
            ("gba", "game.gba", {"other.gba": b"x"}),
            ("psx", "game.cue", {"game.cue": b"x", "run.sh": b"x"}),
            ("gba", "images/game.gba", {"images/game.gba": b"x"}),
        ):
            with self.subTest(system=system, entry=entry), self.assertRaises(ValueError):
                plan(system, entry, files)
        with self.assertRaises(ValueError):
            Resource("game.gba", True, "b"*64)
        with self.assertRaises(ValueError):
            Resource("game.gba", 10, "bad")

    def test_stable_identity_independent_of_revision_and_usb(self):
        first = plan()
        self.assertEqual(replace(first, revision="c"*64).directory, first.directory)
        self.assertNotEqual(replace(first, game="other").directory, first.directory)


class StageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        self.mount = descriptor_mount(self.fd)
        self.allowed = True

    def stage(self, p=None, **options):
        stage = Stage(self.fd, self.mount, p or plan(), revalidate=lambda: self.allowed, **options)
        self.addCleanup(stage.close)
        return stage

    def source(self, root="emulators/roms"):
        return Source("usb-A", self.root/root, False, self.root/"emulators", self.root, self.mount)

    def test_empty_usb_atomic_publish_discovered_by_manual_catalog(self):
        stage = self.stage()
        self.assertTrue(stage.name.startswith(STAGE_PREFIX))
        stage.write("Game.gba", BytesIO(b"resource"))
        self.assertFalse((self.root/"emulators").exists())
        final = self.root/stage.publish()
        self.assertEqual(final.read_bytes(), b"resource")
        self.assertEqual((final.parent/RECEIPT).read_bytes(), stage.plan.receipt)
        self.assertFalse((self.root/stage.name).exists())
        self.assertEqual(final.stat().st_mode & 0o777, 0o644)
        self.assertEqual(final.parent.stat().st_mode & 0o777, 0o755)
        rows = combine((self.source(),))
        self.assertEqual([(r.system, r.source, r.path) for r in rows], [("gba", "usb-A", final)])

    def test_manual_legacy_layout_and_alias(self):
        existing = self.root/"roms/genesis"
        existing.mkdir(parents=True)
        (existing/"Manual.md").write_bytes(b"manual")
        p = plan("megadrive", "Game.md")
        stage = self.stage(p)
        stage.write(p.entrypoint, BytesIO(b"resource"))
        final = self.root/stage.publish()
        self.assertEqual(final.parent.parent, existing)
        self.assertEqual((existing/"Manual.md").read_bytes(), b"manual")
        self.assertEqual(len(combine((self.source("roms"),))), 2)

    def test_custom_layout(self):
        stage = self.stage(folder="my-games", common_layout=True)
        stage.write("Game.gba", BytesIO(b"resource"))
        final = self.root/stage.publish()
        self.assertEqual(final.parent.parent, self.root/"my-games/gba")

    def test_existing_install_not_overwritten(self):
        one = self.stage()
        one.write("Game.gba", BytesIO(b"resource"))
        final = self.root/one.publish()
        second = self.stage(replace(one.plan, revision="c"*64))
        second.write("Game.gba", BytesIO(b"resource"))
        with self.assertRaises(FileExistsError):
            second.publish()
        self.assertEqual(final.read_bytes(), b"resource")
        self.assertTrue((self.root/second.name).exists())
        self.assertEqual((final.parent/RECEIPT).read_bytes(), one.plan.receipt)

    def test_existing_empty_directory_not_overwritten(self):
        stage = self.stage()
        existing = self.root/"emulators/roms/gba"/stage.plan.directory
        existing.mkdir(parents=True)
        inode = existing.stat().st_ino
        stage.write("Game.gba", BytesIO(b"resource"))
        with self.assertRaises(FileExistsError):
            stage.publish()
        self.assertEqual(existing.stat().st_ino, inode)
        self.assertEqual(list(existing.iterdir()), [])

    def test_short_extra_bad_hash_and_retry(self):
        stage = self.stage()
        for data in (b"res", b"resource-extra", b"RESOURCE"):
            with self.assertRaises(ValueError):
                stage.write("Game.gba", BytesIO(data))
            self.assertFalse((self.root/stage.name/"Game.gba").exists())
            with self.assertRaises(ValueError):
                stage.publish()
        stage.write("Game.gba", BytesIO(b"resource"))
        stage.publish()

    def test_rehash_after_staging(self):
        stage = self.stage()
        stage.write("Game.gba", BytesIO(b"resource"))
        (self.root/stage.name/"Game.gba").write_bytes(b"RESOURCE")
        with self.assertRaises(ValueError):
            stage.publish()
        self.assertFalse((self.root/"emulators").exists())

    def test_interruption_preserves_hidden_and_no_auto_substitute(self):
        stage = self.stage()
        def stop():
            raise InterruptedError()
        with self.assertRaises(InterruptedError):
            stage.write("Game.gba", BytesIO(b"resource"), checkpoint=stop)
        stage.write("Game.gba", BytesIO(b"resource"))
        self.allowed = False
        with self.assertRaises(PermissionError):
            stage.publish()
        self.assertFalse((self.root/"emulators").exists())

    def test_unsafe_layout_symlink_rejected(self):
        other = self.root/"other"
        other.mkdir()
        (self.root/"roms").symlink_to(other, target_is_directory=True)
        with self.assertRaises(OSError):
            self.stage()
        self.assertEqual(list(other.iterdir()), [])

    def test_symlink_or_extra_in_stage(self):
        stage = self.stage()
        other = self.root/"outside"
        other.write_bytes(b"resource")
        (self.root/stage.name/"Game.gba").symlink_to(other)
        with self.assertRaises(OSError):
            stage.verify()
        (self.root/stage.name/"Game.gba").unlink()
        stage.write("Game.gba", BytesIO(b"resource"))
        (self.root/stage.name/"extra").write_bytes(b"x")
        with self.assertRaises(ValueError):
            stage.publish()
        self.assertEqual(other.read_bytes(), b"resource")

    def test_hardlinked_resource_rejected(self):
        stage = self.stage()
        outside = self.root/"outside"
        outside.write_bytes(b"resource")
        os.link(outside, self.root/stage.name/"Game.gba")
        with self.assertRaises(PermissionError):
            stage.verify()

    def test_psx_multidisc_ordinary_catalog_only_one_entry(self):
        files = {"Game.m3u": b"Disc 1.cue\nDisc 2.chd\n",
                 "Disc 1.cue": b'FILE "Track 1.bin" BINARY\n TRACK 01 MODE2/2352\n INDEX 01 00:00:00\n',
                 "Track 1.bin": b"track", "Disc 2.chd": b"disc"}
        p = plan("psx", "Game.m3u", files)
        stage = self.stage(p)
        for name, data in files.items():
            stage.write(name, BytesIO(data))
        final = self.root/stage.publish()
        self.assertEqual([r.path for r in combine((self.source(),))], [final])

    def test_missing_or_unreferenced_disc_files_fail(self):
        for files in (
            {"Game.cue": b'FILE "missing.bin" BINARY\n', "Other.bin": b"track"},
            {"Game.cue": b'FILE "Track.bin" BINARY\n', "Track.bin": b"track", "Extra.bin": b"extra"},
            {"Game.cue": b'FILE "../Track.bin" BINARY\n', "Track.bin": b"track"},
        ):
            stage = self.stage(plan("psx", "Game.cue", files))
            for name, data in files.items():
                stage.write(name, BytesIO(data))
            with self.assertRaises(ValueError):
                stage.publish()
        self.assertFalse((self.root/"emulators").exists())

    def test_no_unsafe_rename_fallback(self):
        stage = self.stage()
        stage.write("Game.gba", BytesIO(b"resource"))
        with patch("download_install._rename_noreplace", side_effect=OSError(errno.ENOSYS, "unsupported")):
            with self.assertRaises(OSError):
                stage.publish()
        self.assertFalse((self.root/"emulators/roms/gba"/stage.plan.directory).exists())
        self.assertTrue((self.root/stage.name).exists())

    def test_layout_changes_before_commit(self):
        stage = self.stage()
        stage.write("Game.gba", BytesIO(b"resource"))
        (self.root/"roms").mkdir()
        with self.assertRaises(PermissionError):
            stage.publish()
        self.assertFalse((self.root/"emulators").exists())

    def test_verify_published_receipt_and_resources(self):
        from download_install import verify_published
        stage = self.stage()
        stage.write("Game.gba", BytesIO(b"resource"))
        final = self.root/stage.publish()
        def verify():
            return self.root/verify_published(self.fd, self.mount, stage.plan,
                                              revalidate=lambda: self.allowed)
        self.assertEqual(verify(), final)
        receipt = final.parent/RECEIPT
        receipt.write_bytes(b"forged")
        with self.assertRaises(ValueError):
            verify()
        receipt.write_bytes(stage.plan.receipt)
        final.write_bytes(b"RESOURCE")
        with self.assertRaises(ValueError):
            verify()
        final.write_bytes(b"resource")
        self.allowed = False
        with self.assertRaises(PermissionError):
            verify()

    def test_disk_io_failure_leaves_no_visible_install(self):
        class BrokenStream:
            def read(self, size):
                raise OSError(errno.ENOSPC, "simulated full USB")
        stage = self.stage()
        with self.assertRaises(OSError):
            stage.write("Game.gba", BrokenStream())
        self.assertFalse((self.root/"emulators").exists())
        self.assertTrue((self.root/stage.name).is_dir())
        stage.write("Game.gba", BytesIO(b"resource"))
        stage.publish()

    def test_uncertain_fsync_after_rename_reconciles_without_second_publish(self):
        from download_install import _rename_noreplace, verify_published
        stage = self.stage()
        stage.write("Game.gba", BytesIO(b"resource"))
        renamed = False
        real_fsync = os.fsync
        def rename(*args):
            nonlocal renamed
            _rename_noreplace(*args)
            renamed = True
        def fsync(fd):
            if renamed:
                raise OSError(errno.EIO, "simulated fsync failure after publication")
            real_fsync(fd)
        with patch("download_install._rename_noreplace", side_effect=rename), patch("download_install.os.fsync", side_effect=fsync):
            with self.assertRaises(OSError):
                stage.publish()
        self.assertTrue(stage.published)
        with self.assertRaises(RuntimeError):
            stage.publish()
        path = verify_published(self.fd, self.mount, stage.plan, revalidate=lambda: True)
        self.assertEqual((self.root/path).read_bytes(), b"resource")
