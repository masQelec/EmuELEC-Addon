"""RC5 direct-content/1 admission is independent of root and Cloud service."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from direct_content import engine, validate_offer, revision, verify_descriptor, ROOT
from gaming_v1 import ProtocolError

D = "a" * 64
REV = "b" * 64


def offer(system="mame2010", romset="mame2010", kind="primary"):
    entry = f"roms/{system}/test.zip"
    return dict(result="OFFERED", mode="DIRECT_CONTENT",
                content_set=True, content_digest=D, romset=romset,
                source=str(ROOT / entry), entrypoint=entry,
                files=[dict(path=entry, kind=kind, bytes=1234, revision=REV,
                            sha256=None, strategy="REMOTE_READ")])


class DirectContent(unittest.TestCase):
    def validate(self, data, **kw):
        return validate_offer(data, system=kw.get("system", "mame2010"),
                              fmt=kw.get("fmt", "zip"), romset=kw.get("romset", "mame2010"),
                              prepared_bytes=1234, content_digest=D)

    def test_arcade_and_unsupported_engine(self):
        self.assertEqual(self.validate(offer())["engine"], "mame2010")
        for s in ("mame", "mame2003plus", "arcade", "neogeo"):
            core = "mame2003-plus" if s.startswith("mame") else "fbneo"
            self.assertEqual(engine(s, "zip", core, content_set=True), core)
            self.assertEqual(engine(s, "zip", "mame2010", content_set=True),
                             "mame2010" if s in {"mame", "neogeo"} else None)
        self.assertEqual(engine("nds", "nds", content_set=True), "melonds")
        self.assertEqual(engine("gba", "gba", content_set=True), "mgba")
        self.assertIsNone(engine("saturn", "chd", content_set=True))
        self.assertIsNone(engine("naomi", "zip", "flycast", content_set=True))

    def test_signed_arcade_romset_is_not_substituted(self):
        for system, accepted in (("mame", ("fbneo", "mame2003-plus", "mame2010")),
                                 ("neogeo", ("fbneo", "mame2010"))):
            for core in accepted:
                with self.subTest(system=system, core=core):
                    self.assertEqual(engine(system, "zip", core, content_set=True), core)
            self.assertIsNone(engine(system, "zip", "invalid", content_set=True))
            self.assertIsNone(engine(system, "zip", accepted[0], content_set=False))
        self.assertIsNone(engine("neogeo", "zip", "mame2003-plus", content_set=True))

    def test_pcengine_requires_exact_signed_romset(self):
        self.assertEqual(engine("pcengine", "pce", "mednafen-pce-fast", content_set=True),
                         "mednafen-pce-fast")
        for romset, content_set in ((None, True), ("fbneo", True),
                                    ("mednafen-pce-fast", False)):
            self.assertIsNone(engine("pcengine", "pce", romset, content_set=content_set))

    def test_bios_parent_and_boundaries(self):
        data = offer()
        data["files"].extend([
            dict(path="roms/mame2010/parent.zip", kind="parent", bytes=800,
                 revision=REV, sha256=None, strategy="REMOTE_READ"),
            dict(path="roms/mame2010/test/disk.chd", kind="chd", bytes=60000,
                 revision=REV, sha256=None, strategy="REMOTE_READ"),
            dict(path="bios/neogeo.zip", kind="bios", bytes=8000,
                 revision=REV, sha256=D, strategy="LOCAL_TECHNICAL"),
        ])
        self.assertEqual(len(self.validate(data)["files"]), 4)
        wrong = json.loads(json.dumps(data))
        wrong["files"][1]["kind"] = "track"
        with self.assertRaises(ProtocolError):
            self.validate(wrong)
        for change in (
                ("path", "roms/mame2010/../steal.zip"),
                ("path", "roms/psx/steal.zip"),
                ("strategy", "LOCAL_TECHNICAL")):
            corrupted = json.loads(json.dumps(data))
            corrupted["files"][1][change[0]] = change[1]
            with self.assertRaises(ProtocolError):
                self.validate(corrupted)
        for field in ("entrypoint", "source", "content_digest"):
            bad = json.loads(json.dumps(data))
            bad[field] = "different"
            with self.assertRaises(ProtocolError):
                self.validate(bad)

    def test_descriptor_and_revisions(self):
        relative = "roms/dreamcast/disc.gdi"
        data = dict(mode="DIRECT_CONTENT", content_set=True, content_digest=D,
                    romset=None, entrypoint=relative, source=str(ROOT / relative),
                    files=[dict(path=relative, kind="primary", bytes=1234,
                                revision=REV, sha256=D, strategy="REMOTE_READ"),
                           *[dict(path=f"roms/dreamcast/track{i}.bin", kind="track", bytes=2048,
                                  revision=REV, sha256=None, strategy="REMOTE_READ")
                             for i in (1, 2, 3)],
                           dict(path="bios/dc/dc_boot.bin", kind="bios", bytes=2097152,
                                revision=REV, sha256=D, strategy="LOCAL_TECHNICAL")])
        self.assertEqual(validate_offer(data, system="dreamcast", fmt="gdi", romset=None,
                                        prepared_bytes=1234, content_digest=D)["engine"], "flycast")
        raw = b"3\n1 0 4 2048 track1.bin 0\n2 450 0 2048 track2.bin 0\n3 45000 4 2048 track3.bin 0\n"
        verify_descriptor(relative, data["files"], raw)
        with self.assertRaises(ValueError):
            verify_descriptor(relative, data["files"], raw.replace(b"track3", b"../track3"))
        self.assertEqual(revision("roms/nes/x.nes", 12, 45),
                         hashlib.sha256(b'["roms/nes/x.nes",12,45]\n').hexdigest())
