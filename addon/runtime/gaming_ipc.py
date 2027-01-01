"""Root-only persistent Cloud 2.3.43 Gaming IPC client.

One CONTROL and one BULK connection, owned by EmuELEC's existing supervisor.
No Cloud imports, CLI execution, authentication tokens or automatic mutation replay.
"""
import json
import os
from pathlib import Path
import socket
import stat
import struct
import threading
import time

from gaming_v1 import ProtocolError, unique_object

SOCKET = Path('/run/masqelec-cloud-quiesce/gaming-ipc-v1.sock')
TRANSPORT = 'cloud-gaming-ipc/1'
MAX_REQUEST = 16384
MAX_NATIVE_REQUEST = 8192
MAX_CONTROL = 65536
MAX_BULK = 33554432
REQUIRED = {
    'transport/1': {'capabilities', 'role'},
    'gaming/1': {'capabilities', 'status', 'prepare_gaming', 'confirm_gaming', 'cancel', 'release', 'reconcile'},
    'gaming-mixed/1': {'capabilities', 'open', 'view', 'image', 'prepare', 'status', 'handoff', 'attach', 'cancel', 'release', 'reconcile'},
    'gaming-navigation/1': {'editorial-capabilities', 'view', 'image', 'resolve'},
}
NAVIGATION = 'gaming-navigation/1'
NAVIGATION_INCREMENTAL = {'status', 'changes'}
DOWNLOAD = 'gaming-download/1'
DOWNLOAD_OPS = {'capabilities', 'manifest', 'start', 'read', 'status', 'pause', 'resume', 'cancel', 'reconcile', 'complete'}
DOWNLOAD_NAVIGATION = 'navigation-admission/1'
DOWNLOAD_NAV_OPS = {'navigation-enter', 'navigation-status', 'launch-pause', 'navigation-return'}
NATIVE_CATALOG = 'gaming-native-catalog/1'
NATIVE_CATALOG_OPS = {'capabilities', 'manifest'}
OPTIONAL = {'gaming-media-ro/1': {'pin', 'release'}, DOWNLOAD: DOWNLOAD_OPS,
            NATIVE_CATALOG: NATIVE_CATALOG_OPS}
READ_ONLY = {
    NATIVE_CATALOG: NATIVE_CATALOG_OPS,
    DOWNLOAD: {'capabilities', 'manifest', 'status', 'navigation-status'},
    'gaming-media-ro/1': set(),
    'transport/1': {'capabilities', 'role'},
    'gaming/1': {'capabilities', 'status'},
    'gaming-mixed/1': {'capabilities', 'open', 'view', 'image', 'status'},
    'gaming-navigation/1': REQUIRED[NAVIGATION] | NAVIGATION_INCREMENTAL,
}
BULK = {('gaming-mixed/1', op) for op in ('open', 'view', 'image')} | {
    ('gaming-navigation/1', op) for op in ('view', 'image', 'changes')} | {(DOWNLOAD, 'read'), (NATIVE_CATALOG, 'manifest')}


def _json(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))


def _bytes(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def _read(sock, size, deadline):
    out = bytearray()
    while len(out) < size:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('Cloud IPC deadline')
        sock.settimeout(left)
        fragment = sock.recv(size - len(out))
        if not fragment:
            raise ConnectionError('Cloud IPC disconnected')
        out.extend(fragment)
    return bytes(out)


def _verify_endpoint(path):
    if os.geteuid() != 0:
        raise PermissionError('Cloud IPC requires root supervisor')
    directory = path.parent.lstat()
    endpoint = path.lstat()
    if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != 0
            or stat.S_IMODE(directory.st_mode) != 0o700
            or not stat.S_ISSOCK(endpoint.st_mode) or endpoint.st_uid != 0
            or stat.S_IMODE(endpoint.st_mode) != 0o600):
        raise PermissionError('Cloud IPC endpoint permissions invalid')


class Lane:
    def __init__(self, path, *, bulk=False):
        self.path = Path(path)
        self.bulk = bulk
        self.lock = threading.Lock()
        self.socket = None
        self.last = 0.0
        self.serial = 0
        self.capabilities = None

    def close(self):
        sock, self.socket = self.socket, None
        self.capabilities = None
        if sock is not None:
            sock.close()

    def _roundtrip(self, protocol, request, timeout):
        self.serial += 1
        rid = str(self.serial)
        payload = _bytes({'transport': TRANSPORT, 'id': rid, 'protocol': protocol,
                          'request': request})
        if len(payload) > MAX_REQUEST or len(_bytes(request)) > MAX_NATIVE_REQUEST:
            raise ProtocolError('Cloud IPC request limit', code='REQUEST_LIMIT')
        deadline = time.monotonic() + timeout
        self.socket.settimeout(max(0.001, min(2, timeout)))
        self.socket.sendall(struct.pack('!I', len(payload)) + payload)
        length, = struct.unpack('!I', _read(self.socket, 4, deadline))
        limit = (2 * 1024**2 if (protocol, request['operation']) == (DOWNLOAD, 'read') else
                 2 * 1024**2 + 4096 if (protocol, request['operation']) == (NATIVE_CATALOG, 'manifest') else
                 MAX_BULK if (protocol, request['operation']) in BULK else MAX_CONTROL)
        if not 0 < length <= limit:
            raise ProtocolError('Cloud IPC response limit', code='RESPONSE_LIMIT')
        reply = _json(_read(self.socket, length, deadline))
        if (not isinstance(reply, dict) or reply.get('transport') != TRANSPORT
                or reply.get('id') != rid or ('response' in reply) == ('error' in reply)
                or set(reply) != ({'transport', 'id', 'response'} if 'response' in reply
                                  else {'transport', 'id', 'error'})):
            raise ProtocolError('Cloud IPC envelope mismatch', code='INVALID_RESPONSE')
        self.last = time.monotonic()
        if 'error' in reply:
            error = reply['error']
            code = error.get('code') if isinstance(error, dict) else None
            raise ProtocolError('Cloud IPC transport error', code=code or 'INVALID_RESPONSE')
        response = reply['response']
        if not isinstance(response, dict):
            raise ProtocolError('Cloud IPC native response invalid', code='INVALID_RESPONSE')
        return response

    def _connect(self):
        self.close()
        _verify_endpoint(self.path)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(1)
            sock.connect(str(self.path))
            _, uid, _ = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != 0:
                raise PermissionError('Untrusted Cloud IPC peer')
            self.socket = sock
            caps = self._roundtrip('transport/1', {'operation': 'capabilities'}, 2)
            protocols, limits = caps.get('protocols'), caps.get('limits')
            version = caps.get('cloud_version', '')
            parts = version.split('.')
            if (caps.get('result') != 'OK' or len(parts) != 3
                    or not all(p.isdigit() for p in parts) or tuple(map(int, parts)) < (2, 3, 43)
                    or not isinstance(protocols, dict) or not isinstance(limits, dict)
                    or not all(isinstance(protocols.get(p), list)
                               and ops <= set(protocols[p]) for p, ops in REQUIRED.items())
                    or any(type(limits.get(k)) is not int or limits[k] < v
                           for k, v in (('request_bytes', MAX_REQUEST),
                                        ('legacy_request_bytes', MAX_NATIVE_REQUEST),
                                        ('control_response_bytes', MAX_CONTROL),
                                        ('bulk_response_bytes', MAX_BULK)))
                    or 'independent-bulk-control' not in caps.get('features', ())):
                raise ProtocolError('Cloud 2.3.43 IPC capabilities missing', code='UNSUPPORTED_CAPABILITIES')
            self.capabilities = caps
        except BaseException:
            self.close()
            raise

    def supports(self, protocol):
        caps = self.capabilities or {}
        operations = caps.get('protocols', {}).get(protocol)
        return (protocol in OPTIONAL and isinstance(operations, list)
                and OPTIONAL[protocol] <= set(operations))

    def request(self, protocol, request, timeout, *, single_status=False):
        operation = request.get('operation')
        if operation not in REQUIRED.get(protocol, OPTIONAL.get(protocol, ())) and not (
                protocol == DOWNLOAD and operation in DOWNLOAD_NAV_OPS) and not (
                protocol == NAVIGATION and operation in NAVIGATION_INCREMENTAL):
            raise ProtocolError('Unsupported Cloud IPC operation', code='PROTOCOL_UNAVAILABLE')
        # A long-lived bulk transfer cannot delay CONTROL. Each lane is serialized.
        with self.lock:
            readonly = (operation in READ_ONLY[protocol] and not
                        (protocol == "gaming-mixed/1" and operation == "view"
                         and request.get("extensions") in (["native-tree/1"], ["native-tree/1", "native-squashfs/1"])))
            for attempt in range(2 if readonly and not single_status else 1):
                if self.socket is None or time.monotonic() - self.last >= 50:
                    try:
                        self._connect()  # No mutation sent: connecting is safe.
                    except (ConnectionError, TimeoutError, FileNotFoundError) as error:
                        if not single_status:
                            raise
                        raise ProtocolError('Cloud IPC disconnected', code='CONTROLLER_UNAVAILABLE') from error
                if protocol in OPTIONAL and (not self.supports(protocol) or
                        operation not in self.capabilities['protocols'][protocol]):
                    raise ProtocolError('Optional Cloud IPC protocol unavailable', code='PROTOCOL_UNAVAILABLE')
                if protocol == NAVIGATION and (operation in NAVIGATION_INCREMENTAL or
                        (operation == 'view' and 'generation' in request)):
                    operations = (self.capabilities or {}).get('protocols', {}).get(NAVIGATION, ())
                    if not NAVIGATION_INCREMENTAL <= set(operations):
                        raise ProtocolError('Incremental navigation unavailable', code='PROTOCOL_UNAVAILABLE')
                started = time.monotonic()
                try:
                    result = self._roundtrip(protocol, request, timeout)
                    print('EmuELEC IPC %s/%s: %.3fs' %
                          (protocol, operation, time.monotonic() - started), flush=True)
                    return result
                except ProtocolError as error:
                    if error.code not in ('NEGOTIATION_REQUIRED', 'PROTOCOL_UNAVAILABLE',
                                          'BUSY_NOT_DISPATCHED'):
                        self.close()
                    raise
                except (OSError, TimeoutError, ValueError, UnicodeError, struct.error) as error:
                    self.close()
                    if single_status:
                        code = ('CONTROLLER_UNAVAILABLE' if isinstance(error, (ConnectionError, TimeoutError))
                                else 'INVALID_RESPONSE')
                        raise ProtocolError('Cloud running status unavailable', code=code) from error
                    if readonly and attempt == 0:
                        continue
                    raise ProtocolError('Cloud IPC exchange uncertain' if not readonly else
                                        'Cloud IPC read unavailable', code='IPC_UNCERTAIN' if not readonly else
                                        'CONTROLLER_UNAVAILABLE') from error
        raise ProtocolError('Cloud IPC unavailable', code='CONTROLLER_UNAVAILABLE')


class Gateway:
    def __init__(self, path=SOCKET):
        self.control = Lane(path)
        self.bulk = Lane(path, bulk=True)
        try:
            self.control._connect()
            self.bulk._connect()
            self.features = frozenset(self.control.capabilities.get('features', ())) & frozenset(
                self.bulk.capabilities.get('features', ()))
        except BaseException:
            self.close()
            raise

    def close(self):
        self.control.close()
        self.bulk.close()

    def call(self, protocol, payload, timeout):
        request = _json(payload)
        if not isinstance(request, dict):
            raise ValueError('Invalid native Gaming request')
        lane = self.bulk if (protocol, request.get('operation')) in BULK else self.control
        return _bytes(lane.request(protocol, request, timeout))

    def gaming(self, payload, timeout):
        return self.call('gaming/1', payload, timeout)

    def mixed(self, payload, timeout):
        return self.call('gaming-mixed/1', payload, timeout)

    def mixed_running_status(self, payload, timeout):
        """One read, same control lane; no implicit retry or wire changes."""
        request = _json(payload)
        if (not isinstance(request, dict) or request.get("operation") != "status"
                or request.get("extensions") != ["native-tree/1", "native-squashfs/1"]):
            raise ValueError("Invalid SquashFS running status")
        return _bytes(self.control.request("gaming-mixed/1", request, timeout, single_status=True))

    def mixed_view(self, payload, timeout):
        """Already decoded, bounded and peer-authenticated bulk response."""
        request = _json(payload)
        if not isinstance(request, dict) or request.get("operation") not in {"open", "view"}:
            raise ValueError("Invalid mixed bulk view operation")
        return self.bulk.request("gaming-mixed/1", request, timeout)

    def supports_navigation_incremental(self):
        return all(NAVIGATION_INCREMENTAL <= set(
            (lane.capabilities or {}).get('protocols', {}).get(NAVIGATION, ()))
                   for lane in (self.control, self.bulk))

    def navigation_status(self):
        return self.control.request(NAVIGATION, {"operation": "status"}, 2)

    def navigation_changes(self, generation):
        return self.bulk.request(NAVIGATION, {"operation": "changes", "generation": generation}, 30)

    def navigation_view(self, generation=None):
        request = {"operation": "view"}
        if generation is not None:
            request["generation"] = generation
        return self.bulk.request(NAVIGATION, request, 30)

    def navigation(self, operation, *args):
        if operation in ('view', 'editorial-capabilities') and not args:
            request = {'operation': operation}
        elif operation == 'image' and len(args) == 1:
            request = {'operation': operation, 'sha256': args[0]}
        elif operation == 'resolve' and len(args) == 5:
            request = dict(zip(('operation', 'session', 'boot', 'system', 'game', 'generation'),
                               (operation, *args)))
        else:
            raise ValueError('Invalid Cloud Navigation IPC arguments')
        lane = self.bulk if operation in ('view', 'image') else self.control
        timeout = 30 if operation in ('view', 'image') else (5 if operation == 'resolve' else 2)
        return _bytes(lane.request('gaming-navigation/1', request, timeout))

    def supports_media_ro(self):
        return self.control.supports('gaming-media-ro/1')

    def media_ro(self, operation, **fields):
        if operation not in OPTIONAL['gaming-media-ro/1']:
            raise ValueError('Invalid editorial media operation')
        if 'operation' in fields or 'version' in fields:
            raise ValueError('Reserved editorial media field')
        return self.control.request('gaming-media-ro/1',
                                    {'version': 'gaming-media-ro/1',
                                     'operation': operation, **fields}, 5)

    def download(self, operation, **fields):
        if operation not in DOWNLOAD_OPS | DOWNLOAD_NAV_OPS or 'operation' in fields or 'version' in fields:
            raise ValueError('Invalid download operation')
        lane = self.bulk if operation in ('read', 'manifest') else self.control
        return lane.request(DOWNLOAD, {'operation': operation, **fields},
                            55 if operation == 'read' else 15)

    def native_catalog(self, expected_navigation):
        """Optional G2 metadata only, bound to an already verified navigation view.

        Old Cloud releases need no changes. No method here reserves, launches,
        downloads or changes the state of a native port.
        """
        from native_cloud_catalog import authenticate, navigation_manifest
        expected = dict(navigation_manifest(expected_navigation))
        try:
            caps = self.control.request(NATIVE_CATALOG, {'operation': 'capabilities'}, 2)
        except ProtocolError as error:
            if error.code == 'PROTOCOL_UNAVAILABLE':
                return None
            raise
        if (caps != {'result': 'OK', 'version': NATIVE_CATALOG, 'launch': False, 'download': False}
                or caps.get('launch') is not False or caps.get('download') is not False):
            raise ProtocolError('Native catalog capabilities unverified', code='NATIVE_CATALOG_UNVERIFIED')
        result = self.bulk.request(NATIVE_CATALOG, {'operation': 'manifest',
                                   'generation': expected['generation']}, 30)
        if result == {'result': 'UNAVAILABLE'}:
            return None
        if (set(result) != {'result', 'catalog', 'launch', 'download'}
                or result.get('result') != 'OK' or result.get('launch') is not False
                or result.get('download') is not False):
            raise ProtocolError('Native catalog response unverified', code='NATIVE_CATALOG_UNVERIFIED')
        try:
            return authenticate(result['catalog'], expected)
        except (ValueError, TypeError, OSError, RuntimeError) as error:
            raise ProtocolError('Native catalog authentication failed', code='NATIVE_CATALOG_UNVERIFIED') from error

    def role(self):
        result = self.control.request('transport/1', {'operation': 'role'}, 2)
        if result.get('result') != 'OK' or result.get('role') not in ('MASTER', 'CLIENT'):
            raise ProtocolError('Cloud IPC role unverified', code='ROLE_UNVERIFIED')
        return result['role']
