"""Regression tests for the pilot's admission and release order."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call
from uuid import uuid4

from gaming_v1 import Gaming, ProtocolError
import cloud_pilot as pilot
from supervisor import Journal, Supervisor


class PilotTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.journal = Journal(Path(work.name), boot_id=str(uuid4()))
        self.operations = Mock()
        self.platform = self.operations.platform
        self.platform.kodi_invocation.return_value = "kodi-before"
        self.client = self.operations.cloud
        self.client.session = str(uuid4())
        self.supervisor = Supervisor(self.journal, self.platform, gaming=lambda *_: self.client, source="CLOUD")

    def test_receipt_requires_same_boot_generation_and_title(self):
        boot = self.journal.boot_id
        receipt = pilot.selection(boot, self.client.session)
        pilot.validate_selection(receipt, boot)
        for field in ("boot_id", "generation", "system", "game", "resource", "session_id"):
            with self.assertRaises(ValueError):
                pilot.validate_selection({**receipt, field: ""}, boot)

    def test_other_titles_and_clients_without_pilot_never_call_controller(self):
        exchange = Mock()
        boot = self.journal.boot_id
        for client, resource in ((Gaming(exchange, boot), pilot.RESOURCE),
                                 (Gaming(exchange, boot, pilot=Mock()), "foreign")):
            with self.assertRaisesRegex(ProtocolError, pilot.BLOCKED):
                client.prepare("CLOUD", resources=(resource,))
        exchange.assert_not_called()

    def test_cloud_handoff_cannot_redirect_the_single_file_bind(self):
        boot, session = self.journal.boot_id, self.client.session
        handoff = {
            "boot": boot, "session": session, "generation": pilot.GENERATION, "resource": pilot.RESOURCE,
            "source": str(pilot.CACHE_OBJECT), "target": str(pilot.CONTENT),
            "bytes": pilot.ROM["bytes"], "sha256": pilot.ROM["sha256"],
        }
        self.assertEqual(pilot.cloud_handoff(json.dumps(handoff).encode(), boot, session),
                         pilot.selection(boot, session))
        for field in ("boot", "session", "generation", "resource", "source", "target", "bytes", "sha256"):
            with self.assertRaisesRegex(ValueError, pilot.BLOCKED):
                pilot.cloud_handoff(json.dumps({**handoff, field: "foreign"}).encode(), boot, session)

    def test_kodi_stays_active_when_cloud_refuses_and_recovery_discards_after_exit(self):
        self.client.prepare.side_effect = ProtocolError(pilot.BLOCKED)
        self.assertFalse(self.supervisor.run(defer_release=True))
        self.platform.stop_kodi.assert_not_called()
        self.client.confirm.assert_not_called()
        self.client.pilot_operation.assert_called_once_with("prepare")
        self.client.call.return_value = {"mode": "NORMAL", "result": "ERROR", "reason": "SESSION_UNKNOWN"}
        self.assertFalse(self.supervisor.recover())
        self.assertEqual(self.client.pilot_operation.call_args_list, [call("prepare"), call("discard")])
        self.assertIsNone(self.journal.state["cloud_session"])

    def test_launch_and_release_follow_confirm_and_recovery(self):
        self.assertTrue(self.supervisor.run(defer_release=True))
        self.operations.assert_has_calls([
            call.cloud.pilot_operation("prepare"), call.cloud.prepare("CLOUD", resources=(pilot.RESOURCE,)),
            call.platform.prepare_pilot_binding(), call.cloud.confirm(),
            call.platform.confirm_pilot_binding(self.client), call.platform.check_pvr(),
            call.platform.kodi_invocation(), call.platform.stop_kodi(),
            call.platform.prepare(), call.platform.start_frontend(), call.platform.wait_frontend(),
        ])
        self.client.release.assert_not_called()
        self.operations.reset_mock()
        self.client.call.return_value = {"mode": "GAMING", "result": "CONFIRMED"}
        self.platform.kodi_active.side_effect = (False, True)
        self.platform.kodi_invocation.return_value = "kodi-after"
        self.assertTrue(self.supervisor.recover())
        self.operations.assert_has_calls([
            call.platform.stop_frontend(), call.platform.cleanup(), call.platform.kodi_active(),
            call.platform.start_kodi(), call.platform.kodi_active(), call.cloud.call("status"),
            call.platform.kodi_invocation(), call.cloud.release(reconciled=False),
        ])
        self.assertIsNone(self.journal.state["cloud_session"])
