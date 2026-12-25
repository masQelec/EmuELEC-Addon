"""R19-C: historical-recovery/1 is not ordinary Gaming admission."""
import copy
from contextlib import nullcontext
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import gaming_session
from gaming_mixed import Mixed
from gaming_v1 import ProtocolError
from launch_gate import LaunchGate, prune_failed_setup
import recovery_units
from supervisor import Journal, Supervisor

BOOT = "4d3a998e-aabc-4608-93d4-f907f7d19703"
OLD = "c40647b2-e860-4dfd-8538-14c381ecc6c5"
SESSION = "439c8872-48af-4828-b6a4-9d5694e52652"
RESERVATION = "ff6acc57-eece-425b-9a55-65687f6bf160"
KODI = "7242a00474d14cbfa453e999233fca17"
EXT = "historical-recovery/1"
CAPS = {"version": "gaming-mixed/1", "result": "OK", "extensions": [EXT]}
RECOVERED = {"version": "gaming-mixed/1", "result": "RECOVERED", "boot": BOOT,
             "historical_boot": OLD, "session": SESSION, "reservation": RESERVATION,
             "mode": "NORMAL", "resources": {name: "ABSENT" for name in
             ("mixed_reservation", "mixed_view", "technical_pins", "editorial_pins", "projection")}}


class Exchange:
    def __init__(self, caps=None, response=None):
        self.caps = CAPS if caps is None else caps
        self.response = RECOVERED if response is None else response
        self.requests = []

    def __call__(self, raw, timeout):
        request = json.loads(raw)
        self.requests.append(request)
        reply = self.caps if request["operation"] == "capabilities" else self.response
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, bytes) else json.dumps(reply).encode()


class HistoricalContract(unittest.TestCase):
    def test_exact_negotiation_and_idempotent_request(self):
        exchange = Exchange()
        client = Mixed(exchange, BOOT, SESSION)
        for _ in range(2):
            client.reconcile_historical(OLD, RESERVATION)
        expected = [{"version": "gaming-mixed/1", "operation": "capabilities", "extensions": [EXT]},
                    {"version": "gaming-mixed/1", "operation": "reconcile", "boot": BOOT,
                     "historical_boot": OLD, "session": SESSION, "reservation": RESERVATION,
                     "extensions": [EXT]}]
        self.assertEqual(exchange.requests, expected * 2)
        self.assertFalse(client.direct_content)

    def test_rc16_and_unverified_caps_never_mutate(self):
        for caps in ({"version": "gaming-mixed/1", "result": "OK"},
                     {**CAPS, "extensions": ["direct-content/1"]},
                     {**CAPS, "result": "BLOCKED"}, TimeoutError("IPC"), b"bad"):
            with self.subTest(caps=caps):
                exchange = Exchange(caps=caps)
                with self.assertRaises(ProtocolError):
                    Mixed(exchange, BOOT, SESSION).reconcile_historical(OLD, RESERVATION)
                self.assertEqual([r["operation"] for r in exchange.requests], ["capabilities"])

    def test_every_identity_result_mode_and_resource_is_required(self):
        cases = []
        for field in ("version", "result", "boot", "historical_boot", "session", "reservation", "mode", "resources"):
            missing = copy.deepcopy(RECOVERED)
            del missing[field]
            cases.extend([missing, {**RECOVERED, field: "wrong"}])
        for name in RECOVERED["resources"]:
            for value in (None, "PRESENT", True):
                changed = copy.deepcopy(RECOVERED)
                if value is None:
                    del changed["resources"][name]
                else:
                    changed["resources"][name] = value
                cases.append(changed)
        for result in ("BLOCKED", "RELEASED", "CANCELLED", "SESSION_UNKNOWN",
                       "RESERVATION_UNKNOWN", "INTERFACE_UNVERIFIED"):
            cases.append({**RECOVERED, "result": result})
        cases.extend([TimeoutError("lost reply"), b'{"version":"gaming-mixed/1","result":"RECOVERED","result":"BLOCKED"}'])
        for response in cases:
            with self.subTest(response=response):
                exchange = Exchange(response=response)
                with self.assertRaises(ProtocolError):
                    Mixed(exchange, BOOT, SESSION).reconcile_historical(OLD, RESERVATION)
                self.assertEqual(len(exchange.requests), 2)

    def test_invalid_or_same_boot_never_calls_cloud(self):
        for old, reservation in ((BOOT, RESERVATION), ("invalid", RESERVATION), (OLD, "invalid")):
            exchange = Exchange()
            with self.assertRaises(ProtocolError):
                Mixed(exchange, BOOT, SESSION).reconcile_historical(old, reservation)
            self.assertEqual(exchange.requests, [])


class HistoricalSupervisor(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.journal = Journal(temp.name, boot_id=BOOT)
        self.journal.write("FAILED", restore_pending=True, cloud_session=SESSION, cloud_source="USB",
                           cloud_boot=OLD, mixed_reservation=RESERVATION, kodi_before=KODI,
                           cloud_phase="confirmed", attempts=0)
        self.platform = Mock()
        self.platform.verify_boot_recovery.return_value = "current-kodi"
        self.exchange = Exchange()
        self.gaming = Mock()
        self.supervisor = Supervisor(self.journal, self.platform, gaming=self.gaming,
                                     historical_mixed=lambda boot, session: Mixed(self.exchange, boot, session))

    def pending(self):
        state = json.loads((self.journal.path / "state.json").read_text())
        self.assertEqual(state["cloud_session"], SESSION)
        self.assertEqual(state["mixed_reservation"], RESERVATION)
        self.assertEqual(state["cloud_boot"], OLD)
        self.assertTrue(state["restore_pending"])
        self.assertEqual(state["attempts"], 0)

    def test_recover_preserves_journal_on_timeout_then_retries(self):
        with patch.object(gaming_session, "clear_handoff") as clear:
            self.exchange.response = TimeoutError("IPC")
            self.assertFalse(self.supervisor.recover(check_supervisor=True))
            self.platform.wait_state.assert_not_called()
            self.pending()
            clear.assert_not_called()
            self.exchange.response = RECOVERED
            self.assertTrue(self.supervisor.recover())
            clear.assert_called_once_with(RESERVATION, historical=True)
        self.assertEqual(self.journal.state["historical_recovery_attempts"], 2)
        self.assertFalse(self.journal.state["restore_pending"])
        self.assertIsNone(self.journal.state["cloud_session"])
        self.assertIsNone(self.journal.state["mixed_reservation"])
        self.assertEqual(self.journal.state["cloud_retirement"], "historical_recovered")
        self.platform.stop_kodi.assert_not_called()
        self.platform.start_kodi.assert_not_called()
        self.platform.stop_frontend.assert_not_called()
        self.platform.cleanup.assert_not_called()
        self.gaming.assert_not_called()
        self.assertEqual([r["operation"] for r in self.exchange.requests],
                         ["capabilities", "reconcile"] * 2)

    def test_prelaunch_local_gate_rejects_before_ipc(self):
        self.platform.verify_boot_recovery.side_effect = RuntimeError("Gaming active")
        with patch.object(gaming_session, "clear_handoff") as clear, self.assertRaises(RuntimeError):
            self.supervisor.reconcile_before_launch()
        clear.assert_not_called()
        self.pending()
        self.assertEqual(self.exchange.requests, [])

    def test_kodi_change_or_local_cleanup_failure_preserves_both_ids(self):
        for local, side_effect in ((["old", "new"], None), (["kodi"] * 3, PermissionError("mounted lane")),
                                   (["old", "old", "new"], None)):
            with self.subTest(local=local, side_effect=side_effect):
                self.platform.verify_boot_recovery.side_effect = local
                with patch.object(gaming_session, "clear_handoff", side_effect=side_effect):
                    self.assertFalse(self.supervisor.recover())
                self.pending()

    def test_rc16_blocks_prelaunch_and_does_not_clear(self):
        self.exchange.caps = {"version": "gaming-mixed/1", "result": "OK"}
        with patch.object(gaming_session, "clear_handoff") as clear, self.assertRaises(ProtocolError):
            self.supervisor.reconcile_before_launch()
        clear.assert_not_called()
        self.pending()
        self.assertEqual([r["operation"] for r in self.exchange.requests], ["capabilities"])

    def test_timestamp_updates_loaded_record(self):
        with self.journal.lock(), patch("supervisor.time.time", return_value=12345):
            self.journal.write("FAILED")
        self.assertEqual(json.loads((self.journal.path / "state.json").read_text())["time"], 12345)

    def test_historical_handoff_rejects_mount_and_unsafe_parent(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "handoff"
            with patch.object(gaming_session, "HANDOFF", root):
                with patch("path_trust.read_mounts", return_value=[SimpleNamespace(target=root / RESERVATION)]):
                    with self.assertRaises(PermissionError):
                        gaming_session.clear_handoff(RESERVATION, historical=True)
                with patch("path_trust.read_mounts", return_value=[]):
                    gaming_session.clear_handoff(RESERVATION, historical=True)
                    root.symlink_to(work)
                    with self.assertRaises(PermissionError):
                        gaming_session.clear_handoff(RESERVATION, historical=True)


class RecoveryProvision(unittest.TestCase):
    def test_exact_old_service_migration_and_custom_rejection(self):
        package = Path(__file__).resolve().parents[1] / "addon/recovery" / recovery_units.BOOT_RECOVERY_UNIT
        new = package.read_bytes()
        old = new.replace(b"# Exit 75: deferred historical reconciliation or journal lock contention.\n"
                          b"Restart=on-failure\nRestartSec=120s\nRestartPreventExitStatus=1 2\n",
                          b"Restart=no\n")
        with tempfile.TemporaryDirectory() as work:
            destination = Path(work)
            path = destination / recovery_units.BOOT_RECOVERY_UNIT
            path.write_bytes(old)
            path.chmod(0o644)  # Match the installed unit, independently of umask.
            call, verify = Mock(), Mock()
            with patch.object(recovery_units, "control_lock", return_value=nullcontext()), \
                    patch.object(recovery_units, "idle") as idle:
                recovery_units.migrate_boot_recovery(destination, new, call, verify_empty=verify)
                idle.assert_called_once_with(call, verify)
                call.assert_called_once_with("systemctl", "daemon-reload")
                self.assertEqual(path.read_bytes(), new)
                recovery_units.migrate_boot_recovery(destination, new, call, verify_empty=verify)
                path.write_bytes(b"custom service")
                with self.assertRaises(PermissionError):
                    recovery_units.migrate_boot_recovery(destination, new, call, verify_empty=verify)
                self.assertEqual(path.read_bytes(), b"custom service")

    def test_prune_only_old_terminal_setup_failure(self):
        with tempfile.TemporaryDirectory() as work:
            control = Path(work)
            aged, current, other, fresh = (LaunchGate.create(control) for _ in range(4))
            for gate in (aged, current, fresh):
                gate.publish("RECOVERY_SETUP_FAILED")
            other.publish("RUNNING")
            for gate in (aged, current, other, fresh):
                (gate.directory / "stage").chmod(0o600)
            for gate in (aged, current, other):
                os.utime(gate.directory / "stage", (1, 1))
            now = (fresh.directory / "stage").stat().st_mtime
            with patch("path_trust.read_mounts", return_value=[]):
                prune_failed_setup(control, current.identity, now=now)
            self.assertFalse(aged.directory.exists())
            self.assertTrue(current.directory.exists())
            self.assertTrue(other.directory.exists())
            self.assertTrue(fresh.directory.exists())
