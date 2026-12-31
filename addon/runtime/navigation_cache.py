"""Last validated navigation/sidecar for presentation; not reservation authority."""
import json
import os
from pathlib import Path
import stat

from profile_storage import PROFILE_PARENT, private_parent, atomic_write
from gaming_v1 import ProtocolError

MAX_VIEW = 10 * 1024**2
MAX_NATIVE = 2 * 1024**2
MEDIA_BUDGET = 128 * 1024**2


class Cache:
    def __init__(self, path=None):
        if path is None:
            private_parent()
            path = PROFILE_PARENT / "r32-navigation"
        self.path = Path(path)
        self.path.mkdir(mode=0o700, exist_ok=True)
        self.check(self.path, 0o700)
        self.media = self.path / "images"
        try:
            self.media.mkdir(mode=0o755)
        except FileExistsError:
            pass
        else:
            self.media.chmod(0o755)
        self.check(self.media, 0o755)

    @staticmethod
    def check(path, mode):
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != mode or path.resolve() != path):
            raise PermissionError("Invalid navigation cache directory")

    def read(self, name, maximum):
        fd = os.open(self.path / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise PermissionError("Invalid navigation cache file")
            raw = stream.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError("Navigation cache too large")
        return raw

    def write(self, name, raw, maximum):
        if len(raw) > maximum:
            raise ValueError("Navigation cache too large")
        try:
            if self.read(name, maximum) == raw:
                return
        except (OSError, ValueError):
            pass
        atomic_write(self.path / name, raw)

    def save_view(self, response):
        # The caller has already checked the complete index and digest.
        from persistent_library import stamp
        identity = response["view"]["manifest"]
        try:
            proof = json.loads(self.read("view-receipt.json", 4096))
            if proof == {"manifest": identity, "stamp": stamp(self.path / "view.json")}:
                return
        except (OSError, ValueError):
            pass
        raw = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode()
        self.write("view.json", raw, MAX_VIEW)
        self.write("view-receipt.json", json.dumps({
            "manifest": identity, "stamp": stamp(self.path / "view.json")
        }, separators=(",", ":")).encode(), 4096)

    def offline(self):
        from cloud_navigation import Navigation
        response = json.loads(self.read("view.json", MAX_VIEW))
        response["storage"] = "OFFLINE"
        def unavailable(*args):
            raise ProtocolError("Offline catalog is presentation only")
        view = Navigation(unavailable, response)
        view.offline_cache = True
        view.bind_native(None, cache=self)
        return view

    def native(self, expected):
        from native_cloud_catalog import authenticate
        return authenticate(json.loads(self.read("native.json", MAX_NATIVE)), expected)

    def save_native(self, catalog):
        self.write("native.json", catalog.raw, MAX_NATIVE)

    def bind_media(self):
        from media_ro import TARGET
        self.check(self.media, 0o755)
        return f"--property=BindReadOnlyPaths={self.media}:{TARGET}:norbind"

    def media_remaining(self):
        # Only the existing fallback worker traverses this bounded cache;
        # never scan artwork on the supervisor startup path.
        total = 0
        for path in self.media.iterdir():
            info = path.lstat()
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
        return max(0, MEDIA_BUDGET - total)
