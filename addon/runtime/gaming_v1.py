"""Gaming v1 wire consumer, independent of Cloud's Python implementation."""
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import UUID, uuid4
from xml.etree import ElementTree

from path_trust import TrustedTree

SOURCE = {"LOCAL", "USB"}
POLL_INTERVAL = 0.75
REASON = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


class ProtocolError(RuntimeError):
    def __init__(self, message, *, code=None):
        super().__init__(message)
        self.code = code


def reason_code(response, fallback):
    code = response.get("reason") if isinstance(response, dict) else None
    return code if isinstance(code, str) and REASON.fullmatch(code) else fallback


class GamingTimeout(ProtocolError):
    pass


def uuid_text(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def installed_command(root, *, pilot=False, mixed=False, navigation=False, role=False):
    paths = ("addon.xml", "lib/gaming.py")
    if sum((pilot, mixed, navigation, role)) > 1:
        raise ValueError("Select exactly one Cloud extension")
    if pilot:
        paths += ("lib/gaming_local_pilot.py",)
    if mixed:
        paths += ("lib/gaming_mixed.py",)
    if navigation:
        paths += ("lib/gaming_navigation.py",)
    if role:
        paths += ("lib/device_utils.py", "lib/rclone_two_mount_standalone_role.py")
    tree = TrustedTree(root, paths, scan=("lib",))
    with tree.open() as (fd, expected):
        manifest_fd = os.open("addon.xml", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        with os.fdopen(manifest_fd, "rb") as stream:
            raw_manifest = stream.read(65537)
        if len(raw_manifest) > 65536:
            raise PermissionError("Oversized Cloud addon manifest")
        try:
            manifest = ElementTree.fromstring(raw_manifest)
        except ElementTree.ParseError as error:
            raise PermissionError("Invalid Cloud addon manifest") from error
        if manifest.tag != "addon" or manifest.get("id") != "service.cloud.masqelec":
            raise PermissionError("Unexpected Cloud addon identity")
        tree.verify(expected)

    def invoke(module, arguments, payload, timeout):
        # Record only timings, never filenames, credentials or payloads.
        operation = arguments[0] if arguments else ""
        if mixed or not (pilot or navigation or role):
            try:
                operation = json.loads(payload).get("operation", "")
            except (ValueError, AttributeError):
                operation = ""
        timed = isinstance(operation, str) and operation in {"capabilities", "view", "resolve", "prepare", "handoff",
                              "attach", "confirm", "release"}
        started = time.monotonic()
        with tree.open() as (fd, current):
            if current != expected:
                raise PermissionError("Cloud controller changed")
            entry = (["-c", "from lib.rclone_two_mount_standalone_role import _read_role_standalone; print(_read_role_standalone())"]
                     if role else ["-m", module, *arguments])
            checked = time.monotonic()
            result = subprocess.run(
                ["/usr/bin/python3", "-B", "-X", "pycache_prefix=/dev/null", *entry],
                cwd=f"/proc/self/fd/{fd}", pass_fds=(fd,),
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, input=payload,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, check=False,
            )
            returned = time.monotonic()
            tree.verify(expected)
            if timed:
                verified = time.monotonic()
                print(f"EmuELEC IPC {operation}: trust_pre={checked-started:.3f}s "
                      f"cloud={returned-checked:.3f}s trust_post={verified-returned:.3f}s",
                      flush=True)
            result.check_returncode()
        return result.stdout

    if role:
        return lambda: invoke("", (), b"", 3)
    if pilot:
        return lambda operation, session: invoke("lib.gaming_local_pilot", (operation, session), b"", 30)
    if navigation:
        return lambda *arguments: invoke("lib.gaming_navigation", arguments, b"", 15)
    module = "lib.gaming_mixed" if mixed else "lib.gaming"
    return lambda payload, timeout: invoke(module, (), payload, timeout)


def master_authorized(root):
    """Only positive Cloud 2.3.43 IPC role attestation enables provider access."""
    try:
        from gaming_ipc import Gateway
        gateway = Gateway()
        try:
            return gateway.role() == "MASTER"
        finally:
            gateway.close()
    except (OSError, ValueError, RuntimeError):
        return False


def unique_object(fields):
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("Duplicate Gaming v1 field")
    return result


class Gaming:
    def __init__(self, exchange, boot_id, *, session=None, timeout=3, pilot=None, ipc=False):
        self.exchange = exchange
        self.ipc = ipc
        self.boot = boot_id
        self.session = str(uuid4()) if session is None else session
        self.timeout = timeout
        self.pilot = pilot
        if not uuid_text(self.boot) or not uuid_text(self.session) or not 0 < timeout <= 10:
            raise ValueError("Invalid Gaming client identity or deadline")

    def call(self, operation, *, remaining=None, **fields):
        request = {"version": 1, "operation": operation, "boot_id": self.boot, **fields}
        if operation != "capabilities":
            request["session_id"] = self.session
        # Long mutations use their 2.3.43 operation budget. Status remains
        # short so a blocked controller cannot stall Kodi restoration.
        budget = 20 if operation in {"prepare_gaming", "confirm_gaming", "cancel",
                                     "release", "reconcile"} else self.timeout
        timeout = budget if remaining is None else min(remaining, budget)
        if timeout <= 0:
            raise GamingTimeout("Gaming admission expired", code="ADMISSION_TIMEOUT")
        try:
            raw = self.exchange(json.dumps(request).encode(), timeout)
            if not isinstance(raw, bytes) or not 0 < len(raw) <= 16384:
                raise ValueError("Unexpected Gaming frame size")
            response = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        except subprocess.TimeoutExpired as err:
            raise GamingTimeout(f"Gaming {operation}: controller timeout", code="CONTROLLER_TIMEOUT") from err
        except subprocess.CalledProcessError as err:
            code = "CONTROLLER_ERROR"
            # Nonzero exit is never accepted as admission. A bounded diagnostic
            # reason helps distinguish a Cloud failure from missing/invalid JSON.
            if isinstance(err.stdout, bytes) and 0 < len(err.stdout) <= 16384:
                try:
                    code = reason_code(json.loads(err.stdout, object_pairs_hook=unique_object), code)
                except (ValueError, RecursionError):
                    pass
            raise ProtocolError(f"Gaming {operation}: exit {err.returncode} ({code})", code=code) from err
        except OSError as err:
            raise ProtocolError(f"Gaming {operation}: controller unavailable", code="CONTROLLER_UNAVAILABLE") from err
        except (ValueError, RecursionError, subprocess.SubprocessError) as err:
            raise ProtocolError(f"Gaming {operation}: invalid response", code="INVALID_RESPONSE") from err
        if (not isinstance(response, dict) or type(response.get("version")) is not int
                or response["version"] != 1 or response.get("boot_id") != self.boot
                or response.get("session_id") != request.get("session_id")
                or response.get("mode") not in ("NORMAL", "DRAINING", "GAMING")
                or response.get("result") not in ("OK", "DRAINING", "READY", "BLOCKED", "CONFIRMED",
                                                 "CANCELLED", "RELEASED", "ERROR")):
            raise ProtocolError(f"Gaming {operation}: identity or response mismatch", code="IDENTITY_MISMATCH")
        return response

    def historical_session_absent(self, source):
        """Read-only proof of a historical session's absence, never admission."""
        if source not in SOURCE:
            raise ProtocolError("Historical remote resources require external reconciliation")
        caps = self.call("capabilities")
        sources = caps.get("sources")
        if (caps["mode"] != "NORMAL" or caps["result"] != "OK"
                or not isinstance(sources, list) or source not in sources):
            raise ProtocolError("Cloud is not in verified NORMAL mode")
        request = {"version": 1, "operation": "status", "boot_id": self.boot,
                   "session_id": self.session}
        try:
            raw = self.exchange(json.dumps(request).encode(), self.timeout)
            if not self.ipc:
                raise ProtocolError("Historical CLI status must exit 2")
        except subprocess.CalledProcessError as error:
            # The emergency CLI exits nonzero for native ERROR responses.
            if self.ipc or error.returncode != 2:
                raise ProtocolError("Historical Cloud status unavailable") from error
            raw = error.stdout
        if not isinstance(raw, bytes) or not 0 < len(raw) <= 16384:
            raise ProtocolError("Historical Cloud status unavailable")
        try:
            response = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        except (ValueError, RecursionError) as invalid:
            raise ProtocolError("Invalid historical Cloud status") from invalid
        if (isinstance(response, dict) and type(response.get("version")) is int
                and response["version"] == 1 and response.get("boot_id") == self.boot
                and response.get("session_id") == self.session
                and response.get("mode") == "NORMAL" and response.get("result") == "ERROR"
                and response.get("reason") == "SESSION_UNKNOWN"):
            return
        raise ProtocolError("Historical Gaming session absence unverified")

    def prepare(self, source, *, resources=(), max_wait=20):
        if source == "CLOUD":
            from cloud_pilot import RESOURCE

            if self.pilot is None or tuple(resources) != (RESOURCE,):
                raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED")
        elif source not in SOURCE or resources:
            raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED")
        if not 0 < max_wait <= 30:
            raise ValueError("Invalid admission budget")
        caps = self.call("capabilities")
        sources, deadline = caps.get("sources"), caps.get("deadline_seconds")
        if (caps["result"] != "OK" or not isinstance(sources, list) or source not in sources
                or not all(isinstance(item, str) for item in sources)
                or type(deadline) is not int or deadline <= 0):
            if source == "CLOUD":
                raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED")
            code = reason_code(caps, "UNSUPPORTED_CAPABILITIES")
            raise ProtocolError(f"Gaming capabilities: {code}", code=code)
        end = time.monotonic() + min(deadline, max_wait)
        response = self.call("prepare_gaming", source=source, resources=list(resources), remaining=end - time.monotonic())
        last_reason = reason_code(response, "DRAINING")
        while response["mode"] == "DRAINING" and response["result"] == "DRAINING":
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise GamingTimeout(f"Gaming admission expired ({last_reason})", code="ADMISSION_TIMEOUT")
            # Observe the existing admission; never replay PREPARE while
            # Cloud drains ongoing work.
            # Reserve the final part of the window for the last observation.
            time.sleep(min(POLL_INTERVAL, remaining / 4))
            remaining = end - time.monotonic()
            try:
                response = self.call("status", remaining=remaining)
            except GamingTimeout as error:
                if remaining <= self.timeout or time.monotonic() >= end:
                    raise GamingTimeout(f"Gaming admission expired ({last_reason})",
                                        code="ADMISSION_TIMEOUT") from error
                # Status is observational. A transient timeout can be observed
                # again inside the original deadline; never replay PREPARE.
                continue
            last_reason = reason_code(response, last_reason)
        if time.monotonic() > end:
            raise GamingTimeout(f"Gaming admission expired ({last_reason})", code="ADMISSION_TIMEOUT")
        if response["mode"] != "DRAINING" or response["result"] != "READY" or response.get("blockers") != []:
            if source == "CLOUD":
                raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED", code="CLOUD_RESOURCE_UNVERIFIED")
            code = reason_code(response, "ADMISSION_DENIED")
            raise ProtocolError(f"Gaming admission denied ({code})", code=code)

    def pilot_operation(self, operation):
        if self.pilot is None:
            raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED")
        try:
            return self.pilot(operation, self.session)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED") from error

    def confirm(self):
        try:
            response = self.call("confirm_gaming")
        except ProtocolError as err:
            # A response can be lost after the durable write. Observe only.
            self.call("status")
            raise ProtocolError("Uncertain Gaming confirmation requires recovery") from err
        if response["mode"] != "GAMING" or response["result"] != "CONFIRMED":
            raise ProtocolError("Unconfirmed Gaming transition")

    def cancel(self):
        response = self.call("cancel")
        if response["mode"] != "NORMAL" or response["result"] != "CANCELLED":
            raise ProtocolError("Unconfirmed Gaming cancellation")

    def release(self, *, reconciled=False):
        response = self.call("reconcile" if reconciled else "release")
        if response["mode"] != "NORMAL" or response["result"] != "RELEASED":
            raise ProtocolError("Unverified Gaming release")
