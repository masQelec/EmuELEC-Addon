"""Synthetic signed G2 manifests, never real game data or production keys."""
from base64 import b64encode
from copy import deepcopy
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from cloud_navigation import Navigation
from download_plan import NativePlan
from gaming_ipc import Gateway, Lane, NATIVE_CATALOG, NATIVE_CATALOG_OPS, BULK, READ_ONLY, REQUIRED
from gaming_v1 import ProtocolError
from native_cloud_catalog import authenticate, canonical, DOMAIN, LIBRARY, PORT_SCHEMA, VERSION, sha
from native_registry import GALAXY_ID, GAMES, native_identity

VARIANT = "RMGE01-r0-s1"
MARKER = b"RMGE01 revision 0, setup 1\n"


def inventory(files, directories):
    rows = ([dict(path=path, kind="file", bytes=len(data), sha256=sha(data)) for path, data in files.items()]
            + [dict(path=path, kind="directory") for path in directories])
    return sorted(rows, key=lambda row: row["path"])


def port(entries, *, game=GALAXY_ID, folder="smg"):
    revision = sha(canonical(entries))
    engine = GAMES[GALAXY_ID].variants["aarch64"]
    return dict(schema=PORT_SCHEMA, port_id=game, title="Fixture port", platform="ports", variant=VARIANT,
                revision=revision, remote_root=f"ports/{folder}/revisions/{revision}",
                engine=dict(name=engine.binary, abi="aarch64", adapter=engine.adapter, sha256=engine.sha256),
                runtime_targets=["Amlogic-ng.arm"], entries=entries,
                data_bytes=sum(row.get("bytes", 0) for row in entries))


def navigation():
    from gaming_mixed import canonical as nav_canonical
    index = dict(schema="gaming-navigation/1", library=LIBRARY, games={})
    raw = nav_canonical(index)
    manifest = dict(schema=index["schema"], library=LIBRARY, revision=3, bytes=len(raw), generation=sha(raw))
    return Navigation(None, dict(version=index["schema"], result="OK", storage="UNVERIFIED",
                                 view=dict(manifest=manifest, index=index))), manifest


class SignedCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        folder = Path(cls.tmp.name)
        cls.private, cls.public = folder / "private.pem", folder / "public.pem"
        subprocess.run(["/usr/bin/openssl", "genpkey", "-algorithm", "ED25519", "-out", str(cls.private)],
                       check=True, capture_output=True)
        subprocess.run(["/usr/bin/openssl", "pkey", "-in", str(cls.private), "-pubout", "-out", str(cls.public)],
                       check=True, capture_output=True)

    def setUp(self):
        self.nav, self.binding = navigation()
        self.files = {"gamedata/.prepared": MARKER, "gamedata/data.arc": b"data", "embedded/empty": b""}
        self.dirs = ("gamedata", "embedded", "embedded/empty-dir")
        self.port = port(inventory(self.files, self.dirs))

    def sign(self, value=None, binding=None):
        body = dict(schema=VERSION, navigation=binding or self.binding, port=value or self.port)
        message = Path(self.tmp.name) / "message"
        message.write_bytes(DOMAIN + sha(canonical(body)).encode("ascii"))
        sig = subprocess.run(["/usr/bin/openssl", "pkeyutl", "-sign", "-inkey", str(self.private),
                              "-rawin", "-in", str(message)], check=True, capture_output=True).stdout
        return dict(body=body, signature=b64encode(sig).decode("ascii"))

    def verify(self, envelope):
        return authenticate(envelope, self.binding, key_reader=self.public.read_bytes)

    def test_signed_g2_and_local_policy_not_cloud_hint(self):
        self.port["runtime_targets"] = ["Amlogic-ne.aarch64"]
        checked = self.verify(self.sign())
        self.assertIsInstance(checked.plan, NativePlan)
        self.assertEqual(checked.plan.game, native_identity(GALAXY_ID, VARIANT))
        self.assertEqual(checked.plan.directory, "smg")
        self.assertTrue(checked.supported_target("Amlogic-ng.arm"))
        self.assertFalse(checked.supported_target("Amlogic-ne.aarch64"))
        self.assertEqual(checked.plan.manifest_sha256, sha(checked.raw))
        self.assertEqual(checked.plan.directories, {tuple(x.split("/")) for x in self.dirs})
        self.assertEqual(sum(f.size for f in checked.plan.files), sum(map(len, self.files.values())))

    def test_signed_g7_row_projects_same_identity_as_admitted_usb(self):
        from native_library import navigation_game, unify, local_entry
        from native_session import entry
        from library import combine
        from gaming_mixed import canonical as nav_canonical
        from types import SimpleNamespace
        game = navigation_game(LIBRARY, GALAXY_ID, VARIANT)
        ordinary = "gc-" + "0"*32
        row = dict(platform="ports",format="native",title="Fixture port",description="Signed editorial",
                   images={},availability="UNVERIFIED",resource_revision=self.port["revision"])
        index = dict(schema="gaming-navigation/1",library=LIBRARY,games={game:row,
                     ordinary:dict(platform="gba",format="gba",title="Ordinary",description="",
                                   images={},availability="UNVERIFIED")})
        raw = nav_canonical(index)
        binding = dict(schema=index["schema"],library=LIBRARY,revision=17,bytes=len(raw),generation=sha(raw))
        nav = Navigation(None,dict(version=index["schema"],result="OK",storage="UNVERIFIED",
                                   view=dict(manifest=binding,index=index)))
        gateway = Mock()
        gateway.native_catalog.side_effect = lambda expected: authenticate(
            self.sign(binding=binding), expected, key_reader=self.public.read_bytes)
        nav.bind_native(gateway)
        doc,_ = nav.document(Path("/fixture"),can_resolve=True,remote=True)
        systems={system:{"games":games} for system,games in doc["systems"].items()}
        rows = combine((),SimpleNamespace(library=LIBRARY,systems=systems,directory=Path("/fixture")))
        usb = local_entry(entry(VARIANT,"usb-fixture"),GALAXY_ID,VARIANT,"usb-fixture")
        combined = unify((*rows,usb))
        self.assertEqual(len(combined),2)
        chosen = next(row for row in combined if row.system=="ports")
        self.assertEqual(chosen.strategy,"NATIVE_USB")
        self.assertEqual(chosen.key,native_identity(GALAXY_ID,VARIANT))
        self.assertEqual(dict(chosen.metadata)["desc"],"Signed editorial")
        fallback = next(row for row in unify(rows) if row.system=="ports")
        self.assertEqual(fallback.key,chosen.key)
        self.assertFalse(fallback.available)
        self.assertEqual(fallback.strategy,"CLOUD_RESOURCE_UNVERIFIED")

    def test_unknown_port_is_metadata_only(self):
        checked = self.verify(self.sign(port(self.port["entries"], game="future-port", folder="future")))
        self.assertIsNone(checked.plan)
        self.assertFalse(checked.supported_target("Amlogic-ng.arm"))

    def test_generation_signature_engine_and_path_attacks(self):
        tampered = self.sign()
        tampered["body"]["port"]["title"] = "Not signed"
        with self.assertRaises(ValueError):
            self.verify(tampered)
        with self.assertRaises(ValueError):
            self.verify(self.sign(binding=dict(self.binding, revision=4)))
        for change in (dict(engine=dict(self.port["engine"], sha256="0"*64)),
                       dict(remote_root="/storage/ports/smg"), dict(data_bytes=42), dict(revision="0"*64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify(self.sign(dict(self.port, **change)))
        for name in ("gamedata/../out", "gamedata/DATA.ARC", "gamedata/data.arc/child", "saves/game.sav"):
            entries = inventory(dict(self.files, **{name:b"x"}), self.dirs)
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.verify(self.sign(port(entries)))
        entries = deepcopy(self.port["entries"])
        next(row for row in entries if row["path"] == "embedded/empty")["sha256"] = "f"*64
        with self.assertRaises(ValueError):
            self.verify(self.sign(port(entries)))

    def test_inventory_at_accredited_scale(self):
        # Same shape/count/aggregate bytes as the report; no actual game files.
        dirs = ("gamedata", "embedded", *(f"gamedata/d{i:02}" for i in range(77)))
        files = {f"gamedata/d{i%77:02}/f{i:04}.arc": b"" for i in range(2374)}
        files.update({"gamedata/.prepared": MARKER, "embedded/big.bin": b""})
        rows = inventory(files, dirs)
        big = next(row for row in rows if row["path"] == "embedded/big.bin")
        big.update(bytes=3385183628-len(MARKER), sha256="a"*64)
        checked = self.verify(self.sign(port(rows)))
        self.assertEqual((len(checked.plan.files), len(checked.plan.directories), checked.data_bytes),
                         (2376, 79, 3385183628))
        self.assertLess(len(checked.raw), 2*1024**2)
        self.assertEqual(checked.plan.game, native_identity(GALAXY_ID, VARIANT))

    def test_gateway_uses_exact_validated_binding_and_read_only_lanes(self):
        gateway = Gateway.__new__(Gateway)
        gateway.control, gateway.bulk = Mock(), Mock()
        gateway.control.request.return_value = dict(result="OK", version=VERSION, launch=False, download=False)
        gateway.bulk.request.return_value = dict(result="OK", catalog=self.sign(), launch=False, download=False)
        with patch("native_cloud_catalog.authenticate", side_effect=self.verify_gateway) as auth:
            checked = self.nav.native_catalog(gateway)
        self.assertEqual(checked.port_id, GALAXY_ID)
        auth.assert_called_once()
        gateway.control.request.assert_called_once_with(NATIVE_CATALOG, {"operation":"capabilities"}, 2)
        gateway.bulk.request.assert_called_once_with(NATIVE_CATALOG,
                         {"operation":"manifest", "generation": self.binding["generation"]}, 30)
        self.assertNotIn(NATIVE_CATALOG, REQUIRED)
        self.assertEqual(READ_ONLY[NATIVE_CATALOG], NATIVE_CATALOG_OPS)
        self.assertIn((NATIVE_CATALOG, "manifest"), BULK)
        lane = Lane("/run/fixture.sock")
        lane.capabilities = {"protocols": {}}
        self.assertFalse(lane.supports(NATIVE_CATALOG))

    def verify_gateway(self, envelope, expected):
        self.assertEqual(expected, self.binding)
        return self.verify(envelope)

    def test_gateway_old_unavailable_and_cannot_enable(self):
        gateway = Gateway.__new__(Gateway)
        gateway.control, gateway.bulk = Mock(), Mock()
        gateway.control.request.side_effect = ProtocolError("old", code="PROTOCOL_UNAVAILABLE")
        self.assertIsNone(gateway.native_catalog(self.binding))
        gateway.bulk.request.assert_not_called()
        gateway.control.request.side_effect = None
        gateway.control.request.return_value = dict(result="OK", version=VERSION, launch=True, download=False)
        with self.assertRaises(ProtocolError):
            gateway.native_catalog(self.binding)
        gateway.control.request.return_value["launch"] = False
        gateway.bulk.request.return_value = {"result":"UNAVAILABLE"}
        self.assertIsNone(gateway.native_catalog(self.binding))
        gateway.bulk.request.return_value = dict(result="OK", catalog=self.sign(), launch=False, download=True)
        with self.assertRaises(ProtocolError):
            gateway.native_catalog(self.binding)
