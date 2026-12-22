"""RC7 editorial pin identity and receipt validation; no mount side effects."""
import os
from pathlib import Path
import re
import stat
import uuid

from gaming_v1 import ProtocolError

PROTOCOL = "gaming-media-ro/1"
SOURCE = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/gaming-navigation-v1/images")
TARGET = Path("/run/masqelec-retro-media")
SHA = re.compile(r"[a-f0-9]{64}")


def starttime(pid):
    # comm can contain spaces and parentheses; field 22 follows the last ')'.
    raw = Path("/proc/%d/stat" % pid).read_text()
    fields = raw.rsplit(")", 1)[1].split()
    return int(fields[19])


def identity(generation, boot_id):
    if not isinstance(generation, str) or not SHA.fullmatch(generation):
        raise ValueError("Invalid editorial generation")
    if str(uuid.UUID(boot_id)) != boot_id:
        raise ValueError("Invalid boot identity")
    pid = os.getpid()
    return {"generation": generation, "session": str(uuid.uuid4()),
            "boot_id": boot_id, "pid": pid, "starttime": starttime(pid)}


def receipt(response, request):
    if not isinstance(response, dict) or response.get("result") != "OK":
        raise ProtocolError("Editorial pin unavailable")
    pin = response.get("pin_id")
    if (response.get("generation") != request["generation"]
            or response.get("media_root") != str(TARGET)
            or not isinstance(pin, str) or not 1 <= len(pin) <= 256
            or not pin.isascii() or any(not 33 <= ord(c) <= 126 for c in pin)):
        raise ProtocolError("Invalid editorial pin receipt")
    return {"session": request["session"], "pin_id": pin}


def verify_root():
    # Reject symlinks in every component, not merely the exported leaf.
    for path in reversed((SOURCE, *SOURCE.parents)):
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0:
            raise PermissionError("Untrusted editorial media root")
    info = SOURCE.lstat()
    if info.st_gid != 0 or stat.S_IMODE(info.st_mode) != 0o755:
        raise PermissionError("Invalid editorial media permissions")


def image_path(digest):
    if not isinstance(digest, str) or not SHA.fullmatch(digest):
        raise ValueError("Invalid editorial image digest")
    return TARGET / ("image-" + digest)


def bind_option():
    verify_root()
    return "--property=BindReadOnlyPaths=%s:%s:norbind" % (SOURCE, TARGET)


class MediaPin:
    """Owned by the real supervisor; never release while frontend may be alive."""
    def __init__(self, gateway, generation, boot_id):
        self.gateway = gateway
        self.request = identity(generation, boot_id)
        self.pin = None

    def acquire(self):
        option = bind_option()
        self.pin = receipt(self.gateway.media_ro("pin", **self.request), self.request)
        return option

    def release(self):
        if self.pin is None:
            return
        owner = {key: self.request[key] for key in ("boot_id", "pid", "starttime")}
        result = self.gateway.media_ro("release", **owner, **self.pin)
        if result.get("result") != "RELEASED":
            raise ProtocolError("Editorial pin release not confirmed")
        self.pin = None
