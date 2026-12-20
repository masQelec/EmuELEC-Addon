import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from c13_incremental import (canonical, capability, publish, marker, validate_batch,
                             validate_ack, export_authorized)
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
            self.assertEqual(validate_ack((inbox/"ack-v2.json").read_bytes(), sha, old)["games"][GAME], "APPLIED")
            new = publish(inbox, newer, {IMAGE: PNG})
            self.assertNotEqual(new, sha)
            self.assertFalse((inbox/"ack-v2.json").exists())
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

    def test_orphan_ack_and_other_library_are_not_removed(self):
        with TemporaryDirectory() as work:
            inbox = Path(work)
            receipt = inbox / "ack-v2.json"
            atomic_write(receipt, canonical(ack("f"*64)))
            with self.assertRaises(ValueError):
                publish(inbox, batch(), {IMAGE: PNG})
            self.assertTrue(receipt.exists())
            receipt.unlink()
            sha = publish(inbox, batch(), {IMAGE: PNG})
            atomic_write(receipt, canonical(ack(sha)))
            other = batch()
            other["library"] = "22222222-2222-4333-8444-555555555555"
            with self.assertRaises(ValueError):
                publish(inbox, other, {IMAGE: PNG})
            self.assertEqual(marker(inbox/"ready-v2.json"), sha)
            self.assertTrue(receipt.exists())
