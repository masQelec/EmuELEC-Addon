"""R21 physical follow-up: preserve signed identity, bind a safe PCE name."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cloud_game
from direct_content import ROOT, projected_path, revision, validate_offer
from gaming_session import Session, UNIT, bind_property
from gaming_v1 import ProtocolError
from test_direct_rc5_consumer import LIBRARY, GENERATION, D

RID = "aaaaaaaa-1111-4333-8444-eeeeeeeeeeee"
ENTRY = "roms/pcengine/Legendary Axe II.pce"
IDENTITY = [42, 84, 512, 123, 456]


def descriptor():
    return {"path": ENTRY, "kind": "primary", "bytes": IDENTITY[2],
            "revision": revision(ENTRY, IDENTITY[2], IDENTITY[3]),
            "sha256": None, "strategy": "REMOTE_READ"}


class Projection(unittest.TestCase):
    def test_signed_name_unchanged_and_mount_tuple_has_no_spaces(self):
        lane = Path("/run/masqelec-mixed-game") / RID
        raw = descriptor()
        offer = dict(mode="DIRECT_CONTENT", content_set=True, content_digest=D,
                     romset="mednafen-pce-fast", files=[raw], entrypoint=ENTRY,
                     source=str(ROOT / ENTRY))
        detail = validate_offer(offer, system="pcengine", fmt="pce", romset="mednafen-pce-fast",
                                prepared_bytes=IDENTITY[2], content_digest=D)
        target = projected_path(lane, "pcengine", detail["entrypoint"], "primary")
        self.assertEqual(target, lane / "content.pce")
        self.assertEqual(detail["files"][0], raw)
        self.assertEqual(bind_property("/proc/42/fd/8", target),
                         f"--property=BindReadOnlyPaths=/proc/42/fd/8:{target}:norbind")
        self.assertEqual(projected_path(lane, "mame", "roms/mame/mvsc.zip", "primary"),
                         lane / "roms/mame/mvsc.zip")
        self.assertEqual(projected_path(lane, "psx", "roms/psx/Test Disc.cue", "primary"),
                         lane / "roms/psx/Test Disc.cue")
        self.assertEqual(projected_path(lane, "pcengine", "bios/syscard.pce", "bios"),
                         lane / "bios/syscard.pce")
        for path in ("../bad.pce", "roms/pcengine/game.cue", "roms/nes/demo.pce"):
            with self.subTest(path=path), self.assertRaises(ProtocolError):
                projected_path(lane, "pcengine", path, "primary")

    def test_worker_checks_alias_and_original_revision_before_attach(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            credential = root / "ticket.json"
            lane = root / RID
            (root / "engines.json").write_text(json.dumps({"platform": "Amlogic-ng.arm", "sha256": {}}))
            ticket = dict(boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                          reservation=RID, library=LIBRARY, game="gc-" + "0" * 32,
                          generation=GENERATION, system="pcengine", bytes=IDENTITY[2],
                          strategy="DIRECT_CONTENT", content_set=True, content_digest=D,
                          entrypoint=ENTRY, romset="mednafen-pce-fast",
                          files=[{**descriptor(), "identity": IDENTITY}])
            credential.write_text(json.dumps(ticket))
            with patch.object(cloud_game, "CREDENTIAL", credential), \
                 patch.object(cloud_game, "HANDOFF", root), \
                 patch.object(cloud_game, "verify_bound") as verify, \
                 patch.object(cloud_game, "artifacts", side_effect=lambda r, _, name, *a: r / name), \
                 patch.object(cloud_game, "state_directory", return_value=root), \
                 patch.object(cloud_game, "private_workspace", return_value=root), \
                 patch.object(cloud_game.socket, "socket") as sock, \
                 patch.object(cloud_game, "retroarch", return_value=0) as engine, \
                 patch.dict("os.environ", {"MASQELEC_DATA": str(root)}):
                peer = sock.return_value.__enter__.return_value
                peer.recv.return_value = b"R"
                self.assertEqual(cloud_game.launch(root), 0)
                verify.assert_called_once_with(lane / "content.pce", IDENTITY[2], IDENTITY)
                self.assertIn(str(root / "cores/mednafen_pce_fast_libretro.so"), engine.call_args.args[0])
                self.assertEqual(engine.call_args.args[1], lane / "content.pce")
                peer.connect.assert_called_once_with(str(lane / "attachment"))
                sock.reset_mock(); engine.reset_mock()
                ticket["files"][0]["revision"] = "0" * 64
                credential.write_text(json.dumps(ticket))
                with self.assertRaisesRegex(PermissionError, "Revisión"):
                    cloud_game.launch(root)
                sock.assert_not_called(); engine.assert_not_called()
                ticket["files"][0]["revision"] = descriptor()["revision"]
                credential.write_text(json.dumps(ticket))
                verify.side_effect = PermissionError("Bind remoto no acreditado")
                with self.assertRaises(PermissionError):
                    cloud_game.launch(root)
                sock.assert_not_called(); engine.assert_not_called()

    def test_return_graphics_only_after_verified_exit(self):
        session = Session.__new__(Session)
        platform = Mock()
        platform.kodi_state.return_value = "stopped"
        platform.unit_status.side_effect = lambda unit: ("inactive", "0") if unit == UNIT else ("active", "42")
        progress = Mock()
        session.return_phase(platform, progress, "RESTORING_CATALOG")
        progress.assert_called_once_with("RESTORING_CATALOG")
        progress.reset_mock()
        platform.verify_graphics_released.side_effect = RuntimeError("GPU ocupada")
        session.return_phase(platform, progress, "RESTORING_CATALOG")
        progress.assert_not_called()
        platform.verify_graphics_released.side_effect = None
        platform.unit_status.return_value = ("active", "42")
        platform.unit_status.side_effect = None
        session.return_phase(platform, progress, "RESTORING_CATALOG")
        progress.assert_not_called()
