"""Reconcile only a verified vanished LOCAL/USB session from a previous boot."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from gaming_v1 import Gaming, ProtocolError
from supervisor import Journal, Supervisor

BOOT = "efcf2d0d-b2b5-4aac-857b-81b9a0eecf31"
OLD = "f5b57367-7396-4918-94a1-45df3d1fb263"
SESSION = "bd1b158b-6132-42aa-b241-99c388bb84df"
KODI = "f3516f6d67bf4cf48f9692926a257be2"


class BootRecovery(unittest.TestCase):
    def exchange(self, reply_changes=None, *, status_code=2):
        def exchange(payload, timeout):
            request = json.loads(payload)
            body = {**request, "mode": "NORMAL", "result": "OK"}
            body.pop("operation")
            if request["operation"] == "capabilities":
                return json.dumps({**body, "sources": ["LOCAL", "USB"]}).encode()
            self.assertEqual(request["operation"], "status")
            data = json.dumps({**body, "result": "ERROR", "reason": "SESSION_UNKNOWN",
                               **(reply_changes or {})}).encode()
            if status_code:
                raise subprocess.CalledProcessError(status_code, "controller", output=data)
            return data
        return Mock(side_effect=exchange)

    def test_exact_physical_fixture_not_admission(self):
        exchange = self.exchange()
        client = Gaming(exchange, BOOT, session=SESSION)
        client.historical_session_absent("USB")
        self.assertEqual(exchange.call_count, 2)
        with self.assertRaises(ProtocolError):
            client.call("status")

    def test_wrong_boot_identity_unknown_state_and_exit_rejected(self):
        for changes, code in (({"boot_id": OLD}, 2), ({"session_id": OLD}, 2),
                              ({"mode": "GAMING"}, 2), ({"reason": "RETIREMENT_PENDING"}, 2),
                              ({}, 1), ({}, 0)):
            with self.subTest(changes=changes, code=code), self.assertRaises(ProtocolError):
                Gaming(self.exchange(changes, status_code=code), BOOT,
                       session=SESSION).historical_session_absent("USB")

    def test_ipc_historical_absence_requires_exact_native_response(self):
        Gaming(self.exchange(status_code=0), BOOT, session=SESSION, ipc=True).historical_session_absent("USB")
        for changes, code in (({}, 2), ({"boot_id": OLD}, 0),
                              ({"session_id": OLD}, 0), ({"mode": "GAMING"}, 0),
                              ({"reason": "RETIREMENT_PENDING"}, 0)):
            with self.subTest(changes=changes, code=code), self.assertRaises(ProtocolError):
                Gaming(self.exchange(changes, status_code=code), BOOT,
                       session=SESSION, ipc=True).historical_session_absent("USB")

    def test_local_journal_reconciled_without_release_or_kodi_stop(self):
        with tempfile.TemporaryDirectory() as work:
            journal = Journal(Path(work), boot_id=BOOT)
            journal.write("FAILED", restore_pending=True, cloud_session=SESSION, cloud_source="USB",
                          cloud_boot=OLD, kodi_before=KODI, cloud_phase="confirmed")
            platform = Mock()
            exchange = self.exchange()
            supervisor = Supervisor(journal, platform,
                                    gaming=lambda boot, session: Gaming(exchange, boot, session=session))
            supervisor.reconcile_before_launch()
            self.assertFalse(journal.state["restore_pending"])
            self.assertIsNone(journal.state["cloud_session"])
            self.assertEqual(journal.state["cloud_retirement"], "previous_boot_absent")
            self.assertEqual(platform.verify_boot_recovery.call_count, 2)
            platform.stop_kodi.assert_not_called()
            self.assertEqual(exchange.call_count, 2)

    def test_remote_reservation_or_local_gate_failure_preserves_record(self):
        for extra in ({"cloud_source": "CLOUD"}, {"mixed_reservation": "present"}, {}):
            with tempfile.TemporaryDirectory() as work:
                journal = Journal(Path(work), boot_id=BOOT)
                state = dict(restore_pending=True, cloud_session=SESSION, cloud_source="USB",
                             cloud_boot=OLD, kodi_before=KODI)
                journal.write("FAILED", **{**state, **extra})
                platform = Mock()
                if not extra:
                    platform.verify_boot_recovery.side_effect = RuntimeError("Kodi not recovered")
                gaming = Mock()
                with self.assertRaises(RuntimeError):
                    Supervisor(journal, platform, gaming=gaming).reconcile_before_launch()
                gaming.assert_not_called()
                self.assertTrue(journal.state["restore_pending"])
                self.assertEqual(journal.state["cloud_session"], SESSION)
