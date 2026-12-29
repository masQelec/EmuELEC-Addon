"""Exercise the actual completed-job proof and selective SRAM fallback."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch

from download_personal import verified_pairs, seed_from_origin, stamp_usb_engine, token_for_key
from dispatcher import private_workspace
from storage import Source
from test_download_protocol import GAME, REV
import test_download_host as host_fixture


class Integrated(unittest.TestCase):
    def test_completed_signed_job_and_live_usb_proof(self):
        host_fixture.Host.setUpClass()
        fixture = host_fixture.Host()
        try:
            fixture.setUp()
            with fixture.owner() as host:
                from test_download_admission import IDLE
                self.assertTrue(host.enter(IDLE))
                ident = host.enqueue(fixture.manifest, "USB-A")
                for _ in range(1000):
                    host.tick()
                    if host.completed:
                        break
                    time.sleep(.002)
                self.assertTrue(host.completed)
                source = Source("usb-USB-A", fixture.usb/"roms", False, None, fixture.usb, fixture.mount)
                installed = host.inspect_completed(ident, source)
                local = token_for_key(installed.entry.key)
                cloud = token_for_key(installed.remote_key)
                nav = SimpleNamespace(library=fixture.manifest.plan.library, generation="generation",
                    games={GAME: {"platform":"gba", "format":"gba", "resource_revision":REV}})
                mixed = SimpleNamespace(remote=True, client=SimpleNamespace(direct_prepare=True, clock=lambda:0),
                    pinned=SimpleNamespace(library=nav.library, generation=nav.generation, expires_at=1,
                        platforms={"gba":{GAME:{"format":"gba"}}}), tokens={cloud})
                args = (host, nav, mixed, {local:installed.entry}, {source.identity:(source,fixture.mount)})
                with self.assertRaises(PermissionError):
                    verified_pairs(*args, local)
                self.assertTrue(host.pause_for_launch())
                pairs = verified_pairs(*args, local)
                self.assertEqual(pairs, [dict(cloud=cloud,usb=local,source=source.identity,system="gba",engine="mgba")])
                self.assertEqual(verified_pairs(*args, cloud), pairs)
                nav.games[GAME]["resource_revision"] = "0"*64
                self.assertEqual(verified_pairs(*args, cloud), [])
                nav.games[GAME]["resource_revision"] = REV
                installed.entry.path.write_bytes(b"x"*len(fixture.data))
                with self.assertRaises(ValueError):
                    verified_pairs(*args, cloud)
        finally:
            fixture.doCleanups()
            host_fixture.Host.doClassCleanups()

    def test_both_origins_and_primary_priority(self):
        with TemporaryDirectory() as temp:
            home = Path(temp)
            cloud, usb = "a"*64, "b"*64
            pair = dict(cloud=cloud, usb=usb, source="usb-A", system="gba", engine="mgba")
            remote = private_workspace(home, cloud)
            local = private_workspace(home, usb)
            def put(path, data):
                path.write_bytes(data)
                path.chmod(0o600)
            put(remote/"game.srm", b"cloud")
            with patch("download_personal.shared_pairs", return_value=[pair]):
                self.assertEqual(seed_from_origin(local, home, usb, "gpsp", {}), "EMPTY")
                self.assertEqual(seed_from_origin(local, home, usb, "mgba", {}, staged_gba=True), "FALLBACK")
                self.assertEqual((local/"content.srm").read_bytes(), b"cloud")
                put(local/"content.srm", b"USB latest")
                self.assertEqual(seed_from_origin(local, home, usb, "mgba", {"secret":"fixture"}), "PRIMARY")
                self.assertEqual((remote/"game.srm").read_bytes(), b"cloud")
                (remote/"game.srm").unlink()
                def load(personal, secondary):
                    put(secondary/"content.srm", b"USB latest")
                with patch("usb_persistence.Personal.load_sram", load):
                    self.assertEqual(seed_from_origin(remote, home, cloud, "mgba", {"secret":"fixture"}), "UNVERIFIED_ENGINE")
                    self.assertFalse((remote/"game.srm").exists())
                def load_verified(personal, secondary):
                    load(personal, secondary)
                    stamp_usb_engine(secondary, "mgba")
                with patch("usb_persistence.Personal.load_sram", load_verified):
                    self.assertEqual(seed_from_origin(remote, home, cloud, "mgba", {"secret":"fixture"}), "FALLBACK")
                self.assertEqual((remote/"game.srm").read_bytes(), b"USB latest")
                self.assertEqual((local/"content.srm").read_bytes(), b"USB latest")

    def test_selective_usb_archive(self):
        from io import BytesIO
        from contextlib import contextmanager
        import json
        from zipfile import ZipFile
        from usb_persistence import Personal
        with TemporaryDirectory() as temp:
            path = Path(temp)
            raw = BytesIO()
            with ZipFile(raw, "w") as archive:
                archive.writestr("game.srm", b"save")
                archive.writestr("game.state", b"state must not migrate")
                archive.writestr("remaps/test.rmp", b"remap must not migrate")
            data = raw.getvalue()
            @contextmanager
            def connect(*args):
                yield BytesIO(json.dumps(dict(size=len(data),
                    sha256=hashlib.sha256(data).hexdigest())).encode()+b"\n"+data)
            person = Personal({"secret":"fixture"}, "usb-A", "gba", "b"*64)
            with patch.object(person, "connect", connect):
                person.load_sram(path)
            self.assertEqual(list(path.iterdir()), [path/"game.srm"])
            self.assertEqual((path/"game.srm").read_bytes(), b"save")
