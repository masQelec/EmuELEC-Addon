"""Recovered transients must be reset in dependency order, not replaced."""
from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from r23 import recovery_units as recovery


FRONTEND, SUPERVISOR = recovery.SESSION_UNITS


def status(unit, state="failed", **changes):
    fields = dict(LoadState="loaded", ActiveState=state, MainPID="0", ControlPID="0",
                  FragmentPath="/run/systemd/transient/" + unit, Transient="yes", Job="")
    fields.update(changes)
    return "\n".join(f"{key}={value}" for key, value in fields.items())


class FailedSupervisor(unittest.TestCase):
    def run_case(self, frontend, supervisor, *, pending=False, blocked=False):
        calls = []
        states = {FRONTEND: frontend, SUPERVISOR: supervisor}
        loaded = iter([FRONTEND + " loaded failed\n" + SUPERVISOR + " loaded inactive", ""])

        def call(*args, **kwargs):
            calls.append(args)
            out = next(loaded) if args[1] == "list-units" else states[args[2]] if args[1] == "show" else ""
            return SimpleNamespace(stdout=out, returncode=0)

        with patch.object(recovery, "control_lock", return_value=nullcontext()), \
                patch.object(recovery, "idle", side_effect=RuntimeError("pending") if pending else None):
            if pending or blocked:
                with self.assertRaises(RuntimeError):
                    recovery.retire_previous_session(call, verify_empty=Mock())
            else:
                recovery.retire_previous_session(call, verify_empty=Mock())
        return [args[2] for args in calls if args[1] == "reset-failed"]

    def test_physical_capture_frontend_failed_supervisor_inactive(self):
        self.assertEqual(self.run_case(status(FRONTEND), status(SUPERVISOR, "inactive")), [FRONTEND])

    def test_both_failed_retired_in_dependency_order(self):
        self.assertEqual(self.run_case(status(FRONTEND), status(SUPERVISOR)), [FRONTEND, SUPERVISOR])

    def test_pending_or_untrusted_pair_never_partially_reset(self):
        for other, pending in ((status(SUPERVISOR), True),
                               (status(SUPERVISOR, Transient="no"), False),
                               (status(SUPERVISOR, MainPID="123"), False),
                               (status(SUPERVISOR, "active"), False),
                               (status(SUPERVISOR, Job="42"), False)):
            self.assertEqual(self.run_case(status(FRONTEND), other, pending=pending, blocked=True), [])

    def test_fresh_install_no_mutation(self):
        call = Mock(return_value=SimpleNamespace(stdout="", returncode=0))
        recovery.retire_previous_session(call, verify_empty=Mock())
        self.assertEqual(call.call_count, 1)
