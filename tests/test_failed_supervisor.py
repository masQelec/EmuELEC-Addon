"""Only a recovered, failed transient unit can be retired."""
from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from r23 import recovery_units as recovery


UNIT = "masqelec-retro-supervisor.service"
FAILED = ("LoadState=loaded\nActiveState=failed\nMainPID=0\nControlPID=0\n"
          f"FragmentPath=/run/systemd/transient/{UNIT}\nTransient=yes\n")
MISSING = "LoadState=not-found\nActiveState=inactive\n"


class FailedSupervisor(unittest.TestCase):
    def run_case(self, current, *, pending=False):
        calls = []
        replies = iter([current, current, MISSING])

        def call(*args, **kwargs):
            calls.append(args)
            return SimpleNamespace(stdout=next(replies) if args[1] == "show" else "", returncode=0)

        with patch.object(recovery, "control_lock", return_value=nullcontext()), \
                patch.object(recovery, "idle", side_effect=RuntimeError("pending") if pending else None):
            if pending or current != FAILED:
                with self.assertRaises(RuntimeError):
                    recovery.retire_failed_supervisor(call, verify_empty=Mock())
            else:
                recovery.retire_failed_supervisor(call, verify_empty=Mock())
        return calls

    def test_retire_verified_transient(self):
        self.assertIn(("systemctl", "reset-failed", UNIT), self.run_case(FAILED))

    def test_pending_recovery_or_foreign_unit_blocks(self):
        for current, pending in ((FAILED, True), (FAILED.replace("Transient=yes", "Transient=no"), False),
                                 (FAILED.replace("MainPID=0", "MainPID=123"), False)):
            self.assertNotIn(("systemctl", "reset-failed", UNIT), self.run_case(current, pending=pending))

    def test_fresh_install_no_mutation(self):
        call = Mock(return_value=SimpleNamespace(stdout=MISSING, returncode=1))
        recovery.retire_failed_supervisor(call, verify_empty=Mock())
        self.assertEqual(call.call_count, 1)
