"""Cloud 2.3.43 IPC contract tests with a root-owned AF_UNIX server."""
import json
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from gaming_v1 import ProtocolError
from gaming_ipc import Gateway, Lane, REQUIRED, SOCKET, TRANSPORT, _json, _verify_endpoint
from gaming_ipc import DOWNLOAD, DOWNLOAD_OPS, DOWNLOAD_NAV_OPS


def read_exact(sock, size):
    out = bytearray()
    while len(out) < size:
        part = sock.recv(size - len(out))
        if not part:
            raise EOFError
        out.extend(part)
    return bytes(out)


class FakeServer:
    def __init__(self, path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(path))
        path.chmod(0o600)
        self.sock.listen(4)
        self.sock.settimeout(0.1)
        self.accepted = 0
        self.requests = []
        self.version = "2.3.43"
        self.protocols = {p: sorted(ops) for p, ops in REQUIRED.items()}
        self.drop_mutation = False
        self.busy = False
        self.hold_bulk = None
        self.bulk_started = threading.Event()
        self.stopping = False
        self.workers = []
        self.worker = threading.Thread(target=self.accept, daemon=True)
        self.worker.start()

    def accept(self):
        while not self.stopping:
            try:
                sock, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepted += 1
            thread = threading.Thread(target=self.handle, args=(sock,), daemon=True)
            self.workers.append(thread)
            thread.start()

    def handle(self, sock):
        with sock:
            while not self.stopping:
                try:
                    length, = struct.unpack("!I", read_exact(sock, 4))
                    request = json.loads(read_exact(sock, length))
                    operation = request["request"]["operation"]
                    protocol = request["protocol"]
                    self.requests.append((protocol, operation))
                    if self.drop_mutation and operation == "prepare":
                        return
                    if self.hold_bulk is not None and operation == "image":
                        self.bulk_started.set()
                        self.hold_bulk.wait(3)
                    if self.busy and operation == "prepare":
                        response = {"error": {"code": "BUSY_NOT_DISPATCHED"}}
                    elif (protocol, operation) == ("transport/1", "capabilities"):
                        response = {"response": {
                            "result": "OK", "cloud_version": self.version,
                            "protocols": self.protocols,
                            "limits": {"request_bytes": 16384, "legacy_request_bytes": 8192,
                                       "control_response_bytes": 65536,
                                       "bulk_response_bytes": 33554432},
                            "features": ["independent-bulk-control", "prepare-resolves-direct"]}}
                    elif operation == "role":
                        response = {"response": {"result": "OK", "role": "MASTER"}}
                    else:
                        response = {"response": {"result": "OK", "version": protocol,
                                                 "operation": operation}}
                    body = json.dumps({"transport": TRANSPORT, "id": request["id"], **response}).encode()
                    sock.sendall(struct.pack("!I", len(body)) + body)
                except (OSError, EOFError):
                    return

    def close(self):
        self.stopping = True
        if self.hold_bulk is not None:
            self.hold_bulk.set()
        self.sock.close()
        self.worker.join(1)
        for thread in self.workers:
            thread.join(1)


class ProtocolUtilities(unittest.TestCase):
    def test_reject_duplicate_json(self):
        with self.assertRaises(ValueError):
            _json(b'{"a":1,"a":2}')

    def test_reject_nonfinite_json(self):
        with self.assertRaises(ValueError):
            _json(b'{"x":NaN}')

    def test_request_size_is_bounded_before_send(self):
        lane = Lane(SOCKET)
        with self.assertRaises(ProtocolError) as error:
            lane._roundtrip("gaming-mixed/1", {"operation": "prepare", "x": "z" * 9000}, 1)
        self.assertEqual(error.exception.code, "REQUEST_LIMIT")

    def test_native_view_lost_reply_is_not_replayed(self):
        # G8C view adds native_selection to the existing journal. No connection
        # or real device is required to exercise the Lane retry boundary.
        for extension, attempts, code in ((["native-tree/1"], 1, "IPC_UNCERTAIN"),
                                          (["direct-content/1"], 2, "CONTROLLER_UNAVAILABLE")):
            lane = Lane(SOCKET)
            with patch.object(lane,"_connect"), patch.object(lane,"_roundtrip",
                    side_effect=TimeoutError) as send:
                with self.assertRaises(ProtocolError) as error:
                    lane.request("gaming-mixed/1",
                                 {"operation":"view","extensions":extension},30)
                self.assertEqual(error.exception.code,code)
                self.assertEqual(send.call_count,attempts)

    def test_r33_fix2_running_read_single_attempt_and_strict_errors(self):
        request = {"operation":"status","extensions":["native-tree/1","native-squashfs/1"]}
        for failure, code in ((TimeoutError, "CONTROLLER_UNAVAILABLE"),
                              (ConnectionError, "CONTROLLER_UNAVAILABLE"),
                              (ValueError, "INVALID_RESPONSE"),
                              (PermissionError, "INVALID_RESPONSE")):
            lane = Lane(SOCKET)
            with patch.object(lane,"_connect"), patch.object(lane,"_roundtrip",side_effect=failure) as send:
                with self.assertRaises(ProtocolError) as error:
                    lane.request("gaming-mixed/1",request,2,single_status=True)
                self.assertEqual(error.exception.code,code)
                send.assert_called_once()
        lane = Lane(SOCKET)
        with patch.object(lane,"_connect",side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                lane.request("gaming-mixed/1",request,2,single_status=True)

    def test_r33_fix2_gateway_uses_original_control_lane(self):
        gateway = Gateway.__new__(Gateway)
        gateway.control = Lane(SOCKET)
        request = {"operation":"status","extensions":["native-tree/1","native-squashfs/1"]}
        from gaming_ipc import _bytes
        with patch.object(gateway.control,"request",return_value={"result":"RUNNING"}) as request_call:
            self.assertEqual(_json(gateway.mixed_running_status(_bytes(request),2)),{"result":"RUNNING"})
            request_call.assert_called_once_with("gaming-mixed/1",request,2,single_status=True)
        with self.assertRaises(ValueError):
            gateway.mixed_running_status(_bytes(dict(request,extensions=["native-tree/1"])),2)

    def test_nonroot_cannot_use_root_socket(self):
        with patch("gaming_ipc.os.geteuid", return_value=1000):
            with self.assertRaises(PermissionError):
                _verify_endpoint(SOCKET)


@unittest.skipUnless(os.geteuid() == 0, "root peer required for real AF_UNIX test")
class UnixTransport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        directory = Path(self.tmp.name)
        directory.chmod(0o700)
        self.path = directory / "gaming-ipc-v1.sock"
        self.server = FakeServer(self.path)
        self.client = Gateway(self.path)

    def tearDown(self):
        self.client.close()
        self.server.close()
        self.tmp.cleanup()

    def test_two_independent_negotiated_connections(self):
        self.assertEqual(self.server.accepted, 2)
        self.assertEqual(self.client.role(), "MASTER")
        self.assertEqual(json.loads(self.client.mixed(b'{"operation":"open"}', 2))["operation"], "open")
        self.assertEqual(json.loads(self.client.navigation("resolve", "session", "boot", "gba",
                                                          "gc-" + "0"*32, "f"*64))["operation"], "resolve")
        self.assertEqual(self.server.accepted, 2)

    def test_bulk_does_not_block_control(self):
        self.server.hold_bulk = threading.Event()
        result = []
        worker = threading.Thread(target=lambda: result.append(self.client.navigation("image", "f"*64)))
        worker.start()
        self.assertTrue(self.server.bulk_started.wait(2))
        self.assertEqual(self.client.role(), "MASTER")
        self.server.hold_bulk.set()
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(result), 1)

    def test_mutation_lost_response_never_replayed(self):
        self.server.drop_mutation = True
        with self.assertRaises(ProtocolError) as error:
            self.client.mixed(b'{"operation":"prepare"}', 1)
        self.assertEqual(error.exception.code, "IPC_UNCERTAIN")
        self.assertEqual(self.server.requests.count(("gaming-mixed/1", "prepare")), 1)

    def test_busy_is_explicitly_not_dispatched(self):
        self.server.busy = True
        with self.assertRaises(ProtocolError) as error:
            self.client.mixed(b'{"operation":"prepare"}', 2)
        self.assertEqual(error.exception.code, "BUSY_NOT_DISPATCHED")
        self.assertEqual(self.server.requests.count(("gaming-mixed/1", "prepare")), 1)

    def test_idle_control_reconnect_negotiates_again(self):
        self.client.control.last = time.monotonic() - 61
        self.assertEqual(self.client.role(), "MASTER")
        self.assertEqual(self.server.accepted, 3)

    def test_download_navigation_requires_advertised_operation(self):
        self.server.protocols[DOWNLOAD] = sorted(DOWNLOAD_OPS)
        self.client.control.close()
        self.assertEqual(self.client.download("capabilities")["operation"], "capabilities")
        with self.assertRaises(ProtocolError):
            self.client.download("navigation-enter")
        self.assertNotIn((DOWNLOAD, "navigation-enter"), self.server.requests)
        self.server.protocols[DOWNLOAD] = sorted(DOWNLOAD_OPS | DOWNLOAD_NAV_OPS)
        self.client.control.close()
        self.assertEqual(self.client.download("navigation-enter")["operation"], "navigation-enter")

    def test_missing_protocol_is_rejected(self):
        self.client.close()
        self.server.protocols = {"transport/1": ["capabilities", "role"]}
        with self.assertRaises(ProtocolError):
            Gateway(self.path)

    def test_old_version_is_rejected(self):
        self.client.close()
        self.server.version = "2.3.42"
        with self.assertRaises(ProtocolError):
            Gateway(self.path)


if __name__ == "__main__":
    unittest.main()
