"""Directed tests: the USB admission still fails closed, without polling churn."""
import json
import subprocess
import unittest
from unittest.mock import patch
from uuid import uuid4

from r13.gaming_v1 import Gaming, GamingTimeout, ProtocolError


class Admission(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.calls = []
        self.boot = str(uuid4())

    def advance(self, seconds):
        self.now += seconds

    def scenario(self, statuses, *, deadline=15, latency=1):
        outcomes = iter(statuses)

        def exchange(payload, timeout):
            request = json.loads(payload)
            op = request["operation"]
            self.calls.append((op, self.now, timeout))
            if timeout < latency:
                self.advance(timeout)
                raise subprocess.TimeoutExpired("controller", timeout)
            self.advance(latency)
            result = {"version": 1, "boot_id": self.boot, "mode": "DRAINING"}
            if "session_id" in request:
                result["session_id"] = request["session_id"]
            if op == "capabilities":
                result.update(mode="NORMAL", result="OK", sources=["USB", "LOCAL"], deadline_seconds=deadline)
            elif op == "prepare_gaming":
                self.assertEqual(request["resources"], [])
                result.update(result="DRAINING", reason="ACTIVE_LEASE", blockers=[])
            elif op == "status":
                result.update(next(outcomes))
            return json.dumps(result).encode()

        return Gaming(exchange, self.boot)

    def test_ready_waits_between_observations(self):
        client = self.scenario([{"result": "DRAINING", "reason": "ACTIVE_LEASE"},
                                {"result": "READY", "blockers": []}])
        with patch("r13.gaming_v1.time.monotonic", lambda: self.now), patch("r13.gaming_v1.time.sleep", self.advance):
            client.prepare("USB")
        self.assertEqual([x[0] for x in self.calls], ["capabilities", "prepare_gaming", "status", "status"])
        self.assertGreaterEqual(self.calls[3][1] - self.calls[2][1], 1.75)

    def test_busy_deadline_is_reported_without_replaying_prepare(self):
        client = self.scenario([{"result": "DRAINING", "reason": "ACTIVE_LEASE"}] * 30, deadline=5)
        with patch("r13.gaming_v1.time.monotonic", lambda: self.now), patch("r13.gaming_v1.time.sleep", self.advance):
            with self.assertRaises(GamingTimeout) as error:
                client.prepare("USB")
        self.assertEqual(error.exception.code, "ADMISSION_TIMEOUT")
        self.assertIn("ACTIVE_LEASE", str(error.exception))
        self.assertEqual(sum(op == "prepare_gaming" for op, _, _ in self.calls), 1)
        self.assertLessEqual(self.now, 6)

    def test_verified_blocker_is_not_ignored(self):
        client = self.scenario([{"result": "BLOCKED", "reason": "CRITICAL_WORK"}])
        with patch("r13.gaming_v1.time.monotonic", lambda: self.now), patch("r13.gaming_v1.time.sleep", self.advance):
            with self.assertRaises(ProtocolError) as error:
                client.prepare("USB")
        self.assertEqual(error.exception.code, "CRITICAL_WORK")

    def test_transient_status_timeout_only_retries_observation(self):
        client = self.scenario([{"result": "READY", "blockers": []}])
        original = client.exchange
        failed = False

        def exchange(payload, timeout):
            nonlocal failed
            if json.loads(payload)["operation"] == "status" and not failed:
                failed = True
                self.advance(timeout)
                raise subprocess.TimeoutExpired("controller", timeout)
            return original(payload, timeout)

        client.exchange = exchange
        with patch("r13.gaming_v1.time.monotonic", lambda: self.now), patch("r13.gaming_v1.time.sleep", self.advance):
            client.prepare("USB")
        self.assertTrue(failed)
        self.assertEqual(sum(op == "prepare_gaming" for op, _, _ in self.calls), 1)

    def test_invalid_or_nonzero_response_cannot_admit(self):
        with self.assertRaises(ProtocolError) as invalid:
            Gaming(lambda *_: b"bad", self.boot).call("capabilities")
        self.assertEqual(invalid.exception.code, "INVALID_RESPONSE")

        def failed(*_):
            raise subprocess.CalledProcessError(2, "controller", output=b'{"reason":"CONTROLLER_UNAVAILABLE"}')

        with self.assertRaises(ProtocolError) as nonzero:
            Gaming(failed, self.boot).call("capabilities")
        self.assertEqual(nonzero.exception.code, "CONTROLLER_UNAVAILABLE")
