"""Gaming v1 wire consumer, independent of Cloud's Python implementation."""
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import UUID, uuid4
from xml.etree import ElementTree

from r13.path_trust import TrustedTree

SOURCE = {"LOCAL", "USB"}


class ProtocolError(RuntimeError):
    pass


def uuid_text(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def installed_command(root, *, pilot=False, mixed=False, navigation=False):
    paths = ("addon.xml", "lib/gaming.py")
    if sum((pilot, mixed, navigation)) > 1:
        raise ValueError("Select exactly one Cloud extension")
    if pilot:
        paths += ("lib/gaming_local_pilot.py",)
    if mixed:
        paths += ("lib/gaming_mixed.py",)
    if navigation:
        paths += ("lib/gaming_navigation.py",)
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
        with tree.open() as (fd, current):
            if current != expected:
                raise PermissionError("Cloud controller changed")
            result = subprocess.run(
                ["/usr/bin/python3", "-B", "-X", "pycache_prefix=/dev/null", "-m", module, *arguments],
                cwd=f"/proc/self/fd/{fd}", pass_fds=(fd,),
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, input=payload,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, check=True,
            )
            tree.verify(expected)
        return result.stdout

    if pilot:
        return lambda operation, session: invoke("lib.gaming_local_pilot", (operation, session), b"", 30)
    if navigation:
        return lambda *arguments: invoke("lib.gaming_navigation", arguments, b"", 15)
    module = "lib.gaming_mixed" if mixed else "lib.gaming"
    return lambda payload, timeout: invoke(module, (), payload, timeout)


def unique_object(fields):
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("Duplicate Gaming v1 field")
    return result


class Gaming:
    def __init__(self, exchange, boot_id, *, session=None, timeout=3, pilot=None):
        self.exchange = exchange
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
        if source == "CLOUD":
            from r22.pilot import RESOURCE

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
            raise ProtocolError("Unsupported Gaming v1 capabilities")
        end = time.monotonic() + min(deadline, max_wait)
        response = self.call("prepare_gaming", source=source, resources=list(resources), remaining=end - time.monotonic())
        while response["mode"] == "DRAINING" and response["result"] == "DRAINING":
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise ProtocolError("Gaming admission expired")
            time.sleep(min(0.1, remaining))
            response = self.call("status", remaining=end - time.monotonic())
        if response["mode"] != "DRAINING" or response["result"] != "READY" or response.get("blockers") != []:
            if source == "CLOUD":
                raise ProtocolError("CLOUD_RESOURCE_UNVERIFIED")
            raise ProtocolError("Gaming admission denied")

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
