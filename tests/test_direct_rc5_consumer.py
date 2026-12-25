"""RC5 opt-in, RC4 fallback, pinned session selection and negative proofs."""
from pathlib import Path
import copy
import hashlib
import json
import sys
import unittest
from types import SimpleNamespace
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from direct_content import EXTENSION, ROOT, engine
from gaming_mixed import Mixed, canonical
from gaming_session import Session, bind_property
from gaming_v1 import ProtocolError

BOOT = "11111111-2222-4333-8444-555555555555"
SESSION = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
LIBRARY = "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff"
GENERATION = "b" * 64
D = "c" * 64
REV = "d" * 64


def mixed_view(extended, system="mame2010"):
    row = dict(metadata={"title": "Synthetic arcade set"}, images={},
               strategy="REMOTE_READ", availability="UNVERIFIED")
    if extended:
        row.update(format="zip", romset="mame2010", content_set=True)
    platforms = {system: {"gc-" + "0" * 32: row}}
    body = dict(library=LIBRARY, generation=GENERATION, platforms=platforms)
    return dict(version="gaming-mixed/1", result="OK", **body,
                digest=hashlib.sha256(canonical(body)).hexdigest(),
                expires_at=200, storage="UNVERIFIED")


def response(extended=True):
    result = dict(version="gaming-mixed/1", result="OK", gaming=1,
                  capabilities=["gaming-mixed/1"], preparation=["REMOTE_READ"])
    if extended:
        result.update(extensions=[EXTENSION],
                      limits={"resources": 32, "technical_bytes": 33554432,
                              "descriptor_bytes": 262144})
    return result


class Consumer(unittest.TestCase):
    def make_client(self, *, extended=True):
        operations = []
        def exchange(payload, timeout):
            request = json.loads(payload)
            operations.append(request)
            if request["operation"] == "capabilities":
                if not extended and request.get("extensions"):
                    return json.dumps({"version": "gaming-mixed/1", "result": "BLOCKED",
                                       "reason": "INVALID_OPERATION"}).encode()
                result = response(extended)
            elif request["operation"] == "open":
                result = mixed_view(extended)
            else:
                raise AssertionError(request)
            return json.dumps(result).encode()
        return Mixed(exchange, BOOT, SESSION, clock=lambda: 100), operations

    def test_rc5_negotiates_and_pins_extended_digest(self):
        client, calls = self.make_client()
        self.assertTrue(client.enabled())
        self.assertTrue(client.direct_content)
        pinned = client.open()
        self.assertTrue(pinned.direct)
        self.assertEqual(calls[0]["extensions"], [EXTENSION, "arcade-cache/1"])
        self.assertEqual(calls[1]["extensions"], [EXTENSION])
        self.assertEqual(calls[2]["extensions"], [EXTENSION])
        self.assertEqual(engine("mame2010", "zip", "mame2010", content_set=True),
                         "mame2010")
        tampered = mixed_view(True)
        tampered["platforms"]["mame2010"]["gc-" + "0" * 32]["romset"] = "fbneo"
        from gaming_mixed import parse_view
        with self.assertRaises(ProtocolError):
            parse_view(tampered, 100, extended=True)

    def test_rc4_ignores_unknown_extension_and_falls_back(self):
        requests = []
        def exchange(payload, timeout):
            request = json.loads(payload)
            requests.append(request)
            return json.dumps(response(False) if request["operation"] == "capabilities"
                              else mixed_view(False)).encode()
        client = Mixed(exchange, BOOT, SESSION, clock=lambda: 100)
        self.assertTrue(client.enabled())
        self.assertFalse(client.direct_content)
        self.assertFalse(client.open().direct)
        self.assertEqual(len(requests), 4)
        self.assertNotIn("extensions", requests[2])
        self.assertNotIn("extensions", requests[3])

    def test_rc4_falls_back_to_unextended_open(self):
        client, calls = self.make_client(extended=False)
        self.assertTrue(client.enabled())
        self.assertFalse(client.direct_content)
        self.assertFalse(client.open().direct)
        self.assertEqual([item["operation"] for item in calls],
                         ["capabilities", "capabilities", "capabilities", "open"])
        self.assertNotIn("extensions", calls[-1])

    def test_direct_prepared_handoff_and_changed_digest(self):
        client, _ = self.make_client()
        self.assertTrue(client.enabled())
        pinned = client.open()
        game = "gc-" + "0" * 32
        selected = dict(library=LIBRARY, generation=GENERATION,
                        system="mame2010", game=game,
                        reservation=str(uuid4()))
        base = dict(version="gaming-mixed/1", boot=BOOT, session=SESSION, **selected,
                    strategy="REMOTE_READ", bytes=2 * 1024**3, expires_at=180,
                    content_set=True, content_digest=D)
        prepared = client.prepared(dict(base, result="PREPARED"), selected)
        self.assertEqual(prepared, (2 * 1024**3, None, D))
        entry = "roms/mame2010/demo.zip"
        offer = dict(base, result="OFFERED", mode="DIRECT_CONTENT",
                     entrypoint=entry, source=str(ROOT / entry), romset="mame2010",
                     files=[dict(path=entry, kind="primary", bytes=2 * 1024**3,
                                 revision=REV, sha256=None, strategy="REMOTE_READ")])
        self.assertEqual(client.offered(offer, selected, prepared, Path("/unused"),
                                        row=pinned.platforms["mame2010"][game])["engine"],
                         "mame2010")
        for field in ("content_digest", "source", "romset"):
            invalid = copy.deepcopy(offer)
            invalid[field] = "changed"
            with self.subTest(field=field), self.assertRaises(ProtocolError):
                client.offered(invalid, selected, prepared, Path("/unused"),
                               row=pinned.platforms["mame2010"][game])

    def test_direct_requires_installed_optional_core(self):
        client, _ = self.make_client()
        self.assertTrue(client.enabled())
        pinned = client.open()
        game = "gc-" + "0" * 32
        navigation = SimpleNamespace(library=LIBRARY, generation=GENERATION,
                games={game: {"platform": "mame2010", "format": "zip"}})
        empty = Session(client, pinned, SimpleNamespace(), navigation=navigation,
                        engine_records={})
        self.assertEqual(empty.tokens, {})
        valid = Session(client, pinned, SimpleNamespace(), navigation=navigation,
                        engine_records={"cores/mame2010_libretro.so": "signed"})
        self.assertEqual(len(valid.tokens), 1)

    def test_extended_single_file_is_only_admitted_after_negotiation(self):
        from remote_content import remote_path
        client, _ = self.make_client()
        self.assertTrue(client.enabled())
        for system, fmt, core in (("psp", "iso", "ppsspp"),
                                  ("n64", "z64", "mupen64plus-next"),
                                  ("genesis", "md", "genesis-plus-gx")):
            with self.subTest(system=system):
                selected = dict(library=LIBRARY, generation=GENERATION,
                                system=system, game="gc-" + "0" * 32,
                                reservation=str(uuid4()))
                base = dict(version="gaming-mixed/1", boot=BOOT, session=SESSION,
                            **selected, strategy="REMOTE_READ", bytes=512, expires_at=180)
                expected = client.prepared(dict(base, result="PREPARED"), selected)
                path = str(ROOT / "roms" / system / ("demo." + fmt))
                offer = dict(base, result="OFFERED", source=path)
                row = dict(content_set=False, format=fmt, strategy="REMOTE_READ", romset=None)
                self.assertEqual(client.offered(offer, selected, expected, ROOT, row=row),
                                 Path(path))
                self.assertEqual(engine(system, fmt), core)
                with self.assertRaises(ValueError):
                    remote_path(path, system)
                with self.assertRaises(ProtocolError):
                    client.offered(offer, selected, expected, ROOT,
                                   row={**row, "content_set": True})
                with self.assertRaises(ValueError):
                    client.offered(dict(offer, source=path + ".cue"), selected,
                                   expected, ROOT, row=row)

    def test_frontend_passes_admitted_closure_to_root_bridge(self):
        from dispatcher import cloud_launchable
        for system in ("mame2010", "dreamcast", "fds", "segacd", "psp"):
            self.assertTrue(cloud_launchable(SimpleNamespace(
                source="cloud", strategy="REMOTE_READ", system=system)))
            self.assertFalse(cloud_launchable(SimpleNamespace(
                source="cloud", strategy="CLOUD_RESOURCE_UNVERIFIED", system=system)))
        self.assertFalse(cloud_launchable(SimpleNamespace(
            source="usb", strategy="REMOTE_READ", system="dreamcast")))

    def test_bind_paths_escape_spaces_and_reject_quotes(self):
        self.assertEqual(bind_property("/proc/42/fd/8",
                    "/run/masqelec-mixed-game/x/roms/mame/Test Collection.zip"),
                    r"--property=BindReadOnlyPaths=/proc/42/fd/8:/run/masqelec-mixed-game/x/roms/mame/Test\x20Collection.zip:norbind")
        self.assertEqual(bind_property("/proc/42/fd/8",
                    "/run/masqelec-mixed-game/x/roms/mame/test.zip"),
                    "--property=BindReadOnlyPaths=/proc/42/fd/8:/run/masqelec-mixed-game/x/roms/mame/test.zip:norbind")
        for unsafe in ('/run/x/"unsafe.zip', "/run/x/'unsafe.zip",
                       "/run/x/unsafe\\name.zip", "/run/x/unsafe\nname.zip",
                       "/run/x/unsafe\tname.zip", "/run/x/unsafe\rname.zip"):
            with self.subTest(path=unsafe), self.assertRaises(ValueError):
                bind_property("/proc/42/fd/8", unsafe)


if __name__ == "__main__":
    unittest.main()
