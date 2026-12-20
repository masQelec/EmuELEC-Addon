import copy
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from c13_incremental import (canonical, capability, publish, marker, validate_batch,
                             validate_ack, export_authorized)
from editorial_queue import refresh, update_file, current_ack
from profile_storage import atomic_write

LIBRARY = "11111111-2222-4333-8444-555555555555"
GAME = "gc-" + "0"*32
OTHER = "gc-" + "1"*32
REV = "a"*64
GEN = "b"*64
PNG = b"\x89PNG\r\n\x1a\n" + b"fixture"
IMAGE = hashlib.sha256(PNG).hexdigest()


def batch():
    return {"schema": 2, "library": LIBRARY, "inventory_generation": GEN, "games": {
        GAME: {"resource_revision": REV, "metadata": {"title": "Game", "rating": 0.8},
               "images": {"cover": {"sha256": IMAGE, "bytes": len(PNG), "type": "image/png"}}}}}


def ack(sha, result="APPLIED"):
    return {"schema": 2, "library": LIBRARY, "sha256": sha,
            "generation": "c"*64, "games": {GAME: result}}


def view(revision=1, **rows):
    return SimpleNamespace(library=LIBRARY, generation=GEN if revision == 1 else "d"*64,
                           revision=revision, games=rows)


def row(rev=REV, description="", images=None):
    return {"platform": "gba", "description": description, "images": images or {}, "resource_revision": rev}


class Incremental(unittest.TestCase):
    def test_role_gate_and_rights(self):
        response = {"version": "gaming-navigation/1", "result": "OK", "role": "MASTER",
                    "editorial_protocols": ["c13-editorial/2"]}
        self.assertTrue(capability(canonical(response)))
        for key, value in (("role", "CLIENT"), ("editorial_protocols", [])):
            self.assertFalse(capability(canonical({**response, key: value})))
        with self.assertRaises(PermissionError):
            export_authorized(batch(), {IMAGE: PNG})

    def test_atomic_idempotent_and_ack(self):
        with TemporaryDirectory() as work:
            inbox = Path(work)
            (inbox/"ready.json").write_text("legacy unchanged")
            old = batch()
            sha = publish(inbox, old, {IMAGE: PNG})
            self.assertEqual(marker(inbox/"ready-v2.json"), sha)
            self.assertEqual(sha, publish(inbox, old, {IMAGE: PNG}))
            self.assertEqual((inbox/"generations"/sha/"gaming/media/sha256"/IMAGE[:2]/IMAGE).read_bytes(), PNG)
            newer = batch()
            newer["games"][GAME]["metadata"]["title"] = "New"
            with self.assertRaises(FileNotFoundError):
                publish(inbox, newer, {IMAGE: PNG})
            atomic_write(inbox/"ack-v2.json", canonical(ack("f"*64)))
            with self.assertRaises(ValueError):
                publish(inbox, newer, {IMAGE: PNG})
            atomic_write(inbox/"ack-v2.json", canonical(ack(sha)))
            self.assertEqual(current_ack(inbox, LIBRARY)[1]["games"][GAME], "APPLIED")
            new = publish(inbox, newer, {IMAGE: PNG})
            self.assertNotEqual(new, sha)
            self.assertIsNone(current_ack(inbox, LIBRARY))
            self.assertEqual((inbox/"ready.json").read_text(), "legacy unchanged")

    def test_reject_bad_media_and_paths(self):
        with TemporaryDirectory() as work:
            inbox = Path(work)
            with self.assertRaises(ValueError):
                publish(inbox, batch(), {IMAGE: b"bad"})
            self.assertFalse((inbox/"ready-v2.json").exists())
            bad = batch()
            bad["games"][GAME]["metadata"]["relative_path"] = "/private"
            with self.assertRaises(ValueError):
                validate_batch(bad)
            (inbox/"generations").symlink_to("/tmp")
            with self.assertRaises(OSError):
                publish(inbox, batch(), {IMAGE: PNG})

    def test_partial_and_stale_ack(self):
        obj = batch()
        obj["games"][GAME]["metadata"] = {"genre": "Strategy"}
        validate_batch(obj)
        digest = hashlib.sha256(canonical(obj)).hexdigest()
        self.assertEqual(validate_ack(canonical(ack(digest,"STALE")),digest,obj)["games"][GAME],"STALE")
        with self.assertRaises(ValueError):
            validate_ack(canonical(ack(digest,"PENDING")),digest,obj)

    def test_queue_revision_and_complete(self):
        first, counts = refresh(view(**{GAME: row(), OTHER: row(None)}))
        self.assertEqual(counts["pending"],1)
        self.assertEqual(counts["without_revision"],1)
        first["jobs"][GAME]["status"] = "NO_MATCH"
        same, counts = refresh(view(**{GAME: row(), OTHER: row(None)}),first)
        self.assertEqual(counts["no_match"],1)
        changed, counts = refresh(view(2, **{GAME: row("e"*64)}),same)
        self.assertEqual(counts["pending"],1)
        self.assertNotIn(OTHER,changed["jobs"])
        with self.assertRaises(ValueError):
            refresh(view(**{GAME: row()}), changed)

    def test_queue_ack_does_not_mark_changed_rom(self):
        with TemporaryDirectory() as work:
            directory = Path(work)
            current = view(2, **{GAME: row("e"*64)})
            receipt = (batch(), ack("a"*64))
            self.assertEqual(update_file(directory,current,receipt)["pending"],1)
            unchanged = view(2, **{GAME: row()})
            # A different test library state for the matching revision.
            (directory/(LIBRARY+".json")).unlink()
            self.assertEqual(update_file(directory,unchanged,receipt)["complete"],1)
