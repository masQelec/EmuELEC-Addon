"""Use the published Cloud fixtures with the EmuELEC consumer and unit lifecycle."""

import copy
from base64 import b64encode
import hashlib
import json
import os
from pathlib import Path
import socket
import tempfile
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from r13.gaming_mixed import MAX_ROM, Mixed, parse_view
from r13.gaming_v1 import ProtocolError
from r13.storage import local_source, Mount
from r14.library import combine
from r24.catalog import frontend_view, image_index, load_view, publish_images
from r24.session import Session, UNIT, recover, token_for
from supervisor import Supervisor


class Consumer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture_path = os.environ.get("R24_CLOUD_FIXTURES")
        if not fixture_path:
            raise unittest.SkipTest("Set R24_CLOUD_FIXTURES to the Cloud ee348cc fixture")
        cls.fixture = json.loads(Path(fixture_path).read_bytes())

    def client(self, exchange):
        request = self.fixture["prepare_request"]
        return Mixed(exchange, request["boot"], request["session"], clock=lambda: 100)

    def test_consumes_official_view_and_merges_equal_titles_by_source(self):
        def exchange(payload, _timeout):
            operation = json.loads(payload)["operation"]
            return json.dumps(self.fixture["capabilities" if operation == "capabilities" else "view_offline"]).encode()

        mixed = self.client(exchange)
        self.assertTrue(mixed.enabled())
        pinned = mixed.open()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            games = root / "gba"
            games.mkdir()
            (games / "Advance Wars 2.gba").write_bytes(b"synthetic")
            view = root / "catalog.json"
            view.write_text(json.dumps(frontend_view(pinned)))
            source = local_source(root, mounts=[Mount("fixture", root, "ext4", False)])
            entries = combine([source], cloud=load_view(view))
        self.assertEqual(len(entries), 2)
        self.assertEqual({entry.system for entry in entries}, {"gba"})
        self.assertEqual({entry.source for entry in entries}, {"cloud", "local"})
        self.assertEqual(len({entry.key for entry in entries}), 2)

    def test_rejects_modified_and_expired_catalog(self):
        bad = copy.deepcopy(self.fixture["view_offline"])
        bad["platforms"]["gba"]["advance-wars-2-e"]["metadata"]["title"] = "Cambió"
        with self.assertRaises(ProtocolError):
            parse_view(bad, 100)
        with self.assertRaises(ProtocolError):
            parse_view(self.fixture["view_offline"], 43200)

    def test_remote_and_unsupported_entries_are_visible_with_verified_art(self):
        pinned = parse_view(copy.deepcopy(self.fixture["view_offline"]), 100)
        game = pinned.platforms["gba"]["advance-wars-2-e"]
        payload = b"\x89PNG\r\n\x1a\nfixture"
        digest = hashlib.sha256(payload).hexdigest()
        game["images"]["logo"] = {"bytes": len(payload), "sha256": digest, "type": "image/png"}
        game["strategy"] = "REMOTE_READ"
        pinned.platforms["nes"] = {"demo": {**game, "strategy": None}}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            images, assets = image_index(pinned, root)
            view = frontend_view(pinned, images)
            self.assertIn("lectura remota pendiente", view["systems"]["gba"]["advance-wars-2-e"]["title"])
            self.assertIn("sin conexión", view["systems"]["gba"]["advance-wars-2-e"]["title"])
            self.assertIn("preparación no disponible", view["systems"]["nes"]["demo"]["title"])
            asset = Path(view["systems"]["gba"]["advance-wars-2-e"]["metadata"]["marquee"])
            client = Mock()
            client.call.return_value = {"result": "OK", "sha256": digest, "type": "image/png",
                                        "data": b64encode(payload + b"!").decode()}
            publish_images(client, assets, Event())
            self.assertFalse(asset.exists())
            client.call.return_value["data"] = b64encode(payload).decode()
            publish_images(client, assets, Event())
            self.assertEqual(asset.read_bytes(), payload)

    def test_prepared_identity_and_budget_are_enforced(self):
        mixed = self.client(Mock())
        selection = {key: self.fixture["prepare_request"][key]
                     for key in ("library", "generation", "system", "game", "reservation")}
        prepared = self.fixture["prepared"]
        self.assertEqual(mixed.prepared(prepared, selection), (8388608, prepared["sha256"]))
        for bad in ({"bytes": MAX_ROM + 1}, {"session": prepared["boot"]},
                    {"strategy": "REMOTE_READ"}, {"generation": "0" * 64}, {"result": "EXPIRED"}):
            with self.subTest(bad=bad), self.assertRaises(ProtocolError):
                mixed.prepared({**prepared, **bad}, selection)
        with self.assertRaises(ProtocolError):
            mixed.offered({**prepared, "result": "OFFERED", "source": "/storage/emulators/rogue.gba"},
                          selection, (8388608, prepared["sha256"]), Path("/cache/objects"))

    def test_expected_local_lifecycle_and_dedicated_unit(self):
        prepared = self.fixture["prepared"]
        rid = prepared["reservation"]
        operations = []
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cache = root / "cache"
            source = cache / prepared["sha256"]
            lane = root / "handoff"

            def exchange(payload, _timeout):
                request = json.loads(payload)
                op = request["operation"]
                operations.append(op)
                self.assertEqual(request["reservation"], rid)
                if op == "release":
                    platform.verify_empty_cgroup.assert_called_with("/system.slice/" + UNIT)
                    self.assertTrue((lane / rid / "attachment").is_socket())
                    return json.dumps(self.fixture["released"]).encode()
                change = {"prepare": {}, "handoff": {"result": "OFFERED", "source": str(source)},
                          "attach": {"result": "RUNNING"}}[op]
                return json.dumps({**prepared, **change}).encode()

            mixed = self.client(exchange)
            pinned = parse_view(self.fixture["view_offline"], 100)
            journal, platform = Mock(), Mock()
            worker = []
            acknowledgments = []
            game_reads = iter([("inactive", "0"), ("active", str(os.getpid()))])

            def report_unit(unit):
                return next(game_reads, ("inactive", "0")) if unit == UNIT else ("active", "1")

            def launch_worker(*_command):
                def verify_and_wait():
                    with socket.socket(socket.AF_UNIX) as peer:
                        peer.settimeout(4)
                        peer.connect(str(lane / rid / "attachment"))
                        peer.sendall(b"V")
                        acknowledgments.append(peer.recv(1))

                worker.append(Thread(target=verify_and_wait))
                worker[-1].start()

            journal.state = {"phase": "RUNNING"}
            platform.root = root
            platform.kodi_state.return_value = "stopped"
            platform.unit_status.side_effect = report_unit
            platform.cgroup_pids.return_value = {os.getpid()}
            platform.call.side_effect = launch_worker
            platform.runtime_options.return_value = ["--property=DynamicUser=yes"]
            platform.property.return_value = "success"
            session = Session(mixed, pinned, journal)
            self.assertEqual(session.tokens[token_for(pinned.library, "gba", "advance-wars-2-e")],
                             ("gba", "advance-wars-2-e"))
            proof = {source: ("", "", 0o444), cache: ("", "", 0o700)}
            lstat = Path.lstat

            def fixture_lstat(path):
                result = lstat(path)
                return SimpleNamespace(st_uid=0, st_mode=result.st_mode) if path == lane else result

            with patch("r13.gaming_mixed.uuid4", return_value=UUID(rid)), \
                    patch("r24.session.HANDOFF", lane), patch("r24.session.CACHE_OBJECT", source), \
                    patch.object(Path, "lstat", fixture_lstat), \
                    patch("r24.session.TrustedTree") as trust:
                trust.return_value.verify.return_value = proof
                self.assertTrue(session.play(platform, "gba", "advance-wars-2-e"))
            worker[0].join(4)
            self.assertEqual(acknowledgments, [b"R"])
            self.assertEqual(operations, ["prepare", "handoff", "attach", "release"])
            command = platform.call.call_args.args
            self.assertIn(f"--unit={UNIT}", command)
            self.assertIn(f"--property=BindReadOnlyPaths={source}:{lane / rid / 'content.gba'}:norbind", command)
            journal.write.assert_any_call("RUNNING", mixed_reservation=rid)
            journal.write.assert_called_with("RUNNING", mixed_reservation=None)
            self.assertFalse((lane / rid).exists())

    def test_offline_prepare_retires_selection_and_keeps_catalog(self):
        prepared = self.fixture["prepared"]
        rid = prepared["reservation"]
        mixed = self.client(Mock(side_effect=[json.dumps(self.fixture[name]).encode()
                                             for name in ("offline_without_cache", "cancelled")]))
        pinned = parse_view(self.fixture["view_offline"], 100)
        journal, platform = Mock(), Mock()
        journal.state = {"phase": "RUNNING"}
        with tempfile.TemporaryDirectory() as work, patch("r24.session.HANDOFF", Path(work)), \
                patch("r13.gaming_mixed.uuid4", return_value=UUID(rid)):
            self.assertFalse(Session(mixed, pinned, journal).play(platform, "gba", "advance-wars-2-e"))
        platform.call.assert_not_called()
        journal.write.assert_called_with("RUNNING", mixed_reservation=None)

    def test_uncertain_game_exit_keeps_the_reservation(self):
        journal, platform, client = Mock(), Mock(), Mock()
        journal.state = {"phase": "RESTORING", "mixed_reservation": self.fixture["prepared"]["reservation"]}
        platform.unit_status.return_value = ("active", "90")
        with self.assertRaises(ProtocolError):
            recover(client, journal, platform)
        client.call.assert_not_called()
        journal.write.assert_not_called()

    def test_supervisor_opens_mixed_only_after_v1_confirmed(self):
        boot = self.fixture["prepared"]["boot"]
        session = self.fixture["prepared"]["session"]
        journal, platform, gate, gaming, mixed = Mock(boot_id=boot), Mock(), Mock(), Mock(session=session), Mock()
        platform.kodi_invocation.return_value = "kodi-before"
        mixed.enabled.return_value = True
        mixed.open.return_value = parse_view(self.fixture["view_offline"], 100)
        sequence = Mock()
        sequence.attach_mock(gaming, "v1")
        sequence.attach_mock(mixed, "mixed")
        Supervisor(journal, platform, gaming=lambda *_: gaming, mixed=lambda *_: mixed,
                   source="USB", gate=gate).admit()
        self.assertEqual([entry[0] for entry in sequence.mock_calls],
                         ["mixed.enabled", "v1.prepare", "v1.confirm", "mixed.open"])
        self.assertEqual(platform.admitted_source, "USB")
        self.assertEqual(platform.mixed_session.pinned.generation, self.fixture["prepared"]["generation"])

    def test_usb_remains_admitted_if_the_mixed_view_fails(self):
        boot = self.fixture["prepared"]["boot"]
        session = self.fixture["prepared"]["session"]
        journal, platform, gate, gaming, mixed = Mock(boot_id=boot), Mock(), Mock(), Mock(session=session), Mock()
        platform.kodi_invocation.return_value = "kodi-before"
        platform.mixed_session = None
        mixed.enabled.return_value = True
        mixed.open.side_effect = ProtocolError("Invalid view")
        Supervisor(journal, platform, gaming=lambda *_: gaming, mixed=lambda *_: mixed,
                   source="USB", gate=gate).admit()
        gaming.confirm.assert_called_once()
        self.assertEqual(platform.admitted_source, "USB")
        self.assertIsNone(platform.mixed_session)
