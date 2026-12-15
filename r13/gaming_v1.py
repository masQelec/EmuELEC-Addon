"""Gaming v1 wire consumer, independent of Cloud's Python implementation."""
import json
from pathlib import Path
import stat
import subprocess
import time
from uuid import UUID, uuid4

SOURCE = {"LOCAL", "USB"}


class ProtocolError(RuntimeError):
    pass


def uuid_text(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def installed_command(root):
    root = Path(root)
    if not root.is_absolute():
        raise ValueError("Cloud install needs an absolute path")
    for parent in (root, *root.parents):
        info = parent.lstat()
        if info.st_uid != 0 or info.st_mode & 0o022 or not stat.S_ISDIR(info.st_mode):
            raise PermissionError("Untrusted Cloud addon directory")
    for entry in (root / "lib", *(root / "lib").rglob("*.py")):
        info = entry.lstat()
        if (info.st_uid != 0 or info.st_mode & 0o022 or
                not (stat.S_ISDIR(info.st_mode) if entry == root / "lib" else stat.S_ISREG(info.st_mode))):
            raise PermissionError("Untrusted Cloud module")
    if not (root / "lib/gaming.py").is_file():
        raise PermissionError("Missing verified Cloud Gaming entrypoint")

    def exchange(payload, timeout):
        result = subprocess.run(
            ["/usr/bin/python3", "-B", "-m", "lib.gaming"], cwd=root,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, input=payload,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, check=True,
        )
        return result.stdout

    return exchange


def unique_object(fields):
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("Duplicate Gaming v1 field")
    return result


class Gaming:
    def __init__(self, exchange, boot_id, *, session=None, timeout=3):
        self.exchange = exchange
        self.boot = boot_id
        self.session = str(uuid4()) if session is None else session
        self.timeout = timeout
        if not uuid_text(self.boot) or not uuid_text(self.session) or not 0 < timeout <= 10:
            raise ValueError("Invalid Gaming client identity or deadline")

    def call(self, operation, *, remaining=None, **fields):
        request = {"version": 1, "operation": operation, "boot_id": self.boot, **fields}
        if operation != "capabilities":
            request["session_id"] = self.session
        timeout = self.timeout if remaining is None else min(remaining, self.timeout)
        if timeout <= 0:
            raise ProtocolError("Gaming admission expired")
        try:
            raw = self.exchange(json.dumps(request).encode(), timeout)
            if not isinstance(raw, bytes) or not 0 < len(raw) <= 16384:
                raise ValueError("Unexpected Gaming frame size")
            response = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        except (OSError, ValueError, subprocess.SubprocessError) as err:
            raise ProtocolError("Unverified Gaming response") from err
        if (not isinstance(response, dict) or type(response.get("version")) is not int
                or response["version"] != 1 or response.get("boot_id") != self.boot
                or response.get("session_id") != request.get("session_id")
                or response.get("mode") not in {"NORMAL", "DRAINING", "GAMING"}
                or response.get("result") not in {"OK", "DRAINING", "READY", "BLOCKED", "CONFIRMED",
                                                 "CANCELLED", "RELEASED", "ERROR"}):
            raise ProtocolError("Gaming v1 identity or response mismatch")
        return response

    def prepare(self, source, *, resources=(), max_wait=20):
        # C13's v1 only negotiates LOCAL and USB. A catalogue is not launch admission.
        if source not in SOURCE or resources:
            raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED")
        if not 0 < max_wait <= 30:
            raise ValueError("Invalid admission budget")
        caps = self.call("capabilities")
        sources, deadline = caps.get("sources"), caps.get("deadline_seconds")
        if (caps["result"] != "OK" or not isinstance(sources, list) or source not in sources
                or not all(isinstance(item, str) for item in sources)
                or type(deadline) is not int or deadline <= 0):
            raise ProtocolError("Unsupported Gaming v1 capabilities")
        end = time.monotonic() + min(deadline, max_wait)
        response = self.call("prepare_gaming", source=source, resources=[], remaining=end - time.monotonic())
        while response["mode"] == "DRAINING" and response["result"] == "DRAINING":
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise ProtocolError("Gaming admission expired")
            time.sleep(min(0.1, remaining))
            response = self.call("status", remaining=end - time.monotonic())
        if response["mode"] != "DRAINING" or response["result"] != "READY" or response.get("blockers") != []:
            raise ProtocolError("Gaming admission denied")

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
