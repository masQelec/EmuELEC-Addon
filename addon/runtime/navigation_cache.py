"""Last validated navigation/sidecar for presentation; not reservation authority."""
import json
import os
from pathlib import Path
import stat

from profile_storage import PROFILE_PARENT, private_parent, atomic_write
from gaming_v1 import ProtocolError
from gaming_ipc import _json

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

    @staticmethod
    def inode(info):
        return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]

    def read(self, name, maximum, *, stamped=False):
        fd = os.open(self.path / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise PermissionError("Invalid navigation cache file")
            raw = stream.read(maximum + 1)
            identity = self.inode(info)
            if len(raw) > maximum or identity != self.inode(os.fstat(fd)):
                raise ValueError("Navigation cache too large or changed during read")
            return (raw, identity) if stamped else raw

    def write(self, name, raw, maximum):
        if len(raw) > maximum:
            raise ValueError("Navigation cache too large")
        try:
            if self.read(name, maximum) == raw:
                return
        except (OSError, ValueError):
            pass
        atomic_write(self.path / name, raw)

    def _receipt(self, manifest, identity):
        return {"schema": 2, "manifest": manifest, "stamp": identity}

    def _read_receipt(self):
        try:
            return _json(self.read("view-receipt.json", 4096))
        except (OSError, ValueError):
            return None

    def _record(self, manifest, identity):
        self.write("view-receipt.json", json.dumps(self._receipt(manifest, identity),
                   separators=(",", ":")).encode(), 4096)

    def save_view(self, response):
        # The caller has already checked the complete index and digest.
        from persistent_library import stamp
        identity = response["view"]["manifest"]
        try:
            if self._read_receipt() == self._receipt(identity, stamp(self.path / "view.json")):
                return
        except (OSError, ValueError):
            pass
        raw = json.dumps(response, ensure_ascii=False, separators=(",", ":"),
                         allow_nan=False).encode()
        # View is the commit point. If interrupted before the receipt, the
        # next reader verifies the whole view once before accrediting it.
        self.write("view.json", raw, MAX_VIEW)
        self._record(identity, stamp(self.path / "view.json"))

    def load_view(self, command):
        from cloud_navigation import Navigation
        from persistent_library import stamp
        raw, identity = self.read("view.json", MAX_VIEW, stamped=True)
        response = _json(raw)
        manifest = response["view"]["manifest"]
        committed = self._read_receipt() == self._receipt(manifest, identity)
        view = Navigation(command, response, _committed=committed)
        if not committed:
            if stamp(self.path / "view.json") != identity:
                raise ValueError("Navigation cache replaced during validation")
            try:
                self._record(manifest, identity)
            except OSError:
                pass
        return response, view

    def offline(self):
        def unavailable(*args):
            raise ProtocolError("Offline catalog is presentation only")
        _, view = self.load_view(unavailable)
        view.storage = "OFFLINE"
        view.offline_cache = True
        view.bind_native(None, cache=self)
        return view

    def sync(self, gateway):
        """One local IPC synchronization; Cloud owns remote synchronization."""
        from cloud_navigation import Navigation, VERSION, GAME, validate_manifest
        from gaming_mixed import matches, SHA256
        try:
            cached, current = self.load_view(gateway.navigation)
        except (OSError, ValueError, RuntimeError, TypeError, KeyError):
            cached = current = None
        previous = cached["view"]["manifest"] if cached else None

        def check_new(manifest):
            validate_manifest(manifest)
            if previous and (manifest["library"] != previous["library"]
                    or manifest["revision"] < previous["revision"]
                    or (manifest["revision"] == previous["revision"] and manifest != previous)):
                raise ValueError("Navigation rollback or conflicting revision")

        def publish(response, mode, target=None):
            view = Navigation(gateway.navigation, response)
            manifest = response["view"]["manifest"]
            check_new(manifest)
            if target is not None and manifest != target:
                raise ValueError("Navigation changed during synchronization")
            try:
                self.save_view(response)
            except (OSError, ValueError):
                print("R32 NAVIGATION_CACHE=WRITE_FAILED", flush=True)
            print("R32 NAVIGATION=" + mode, flush=True)
            return view

        def reply(result):
            if result.get("version") != VERSION or result.get("result") in ("BLOCKED", "UNAVAILABLE"):
                raise ProtocolError("Cloud navigation unavailable")
            return result

        def legacy():
            return publish(gateway.navigation_view(), "LEGACY")

        if not gateway.supports_navigation_incremental():
            return legacy()
        try:
            status = reply(gateway.navigation_status())
            if (status.get("result") != "OK" or set(status) != {
                    "version", "result", "manifest", "native", "editorial_revision", "native_revision"}
                    or type(status["native"]) is not bool
                    or (status["native"] and not matches(SHA256, status["native_revision"]))
                    or (not status["native"] and status["native_revision"] is not None)):
                raise ValueError("Invalid navigation status")
            target = status["manifest"]
            check_new(target)
            if type(status["editorial_revision"]) is not int or status["editorial_revision"] != target["revision"]:
                raise ValueError("Invalid editorial revision")
            if previous == target:
                # The status is a catalogue observation, not a storage probe.
                current.storage = "UNVERIFIED"
                print("R32 NAVIGATION=UNCHANGED", flush=True)
                view = current
            else:
                view = None
                if current is not None:
                    delta = reply(gateway.navigation_changes(current.generation))
                    try:
                        if delta.get("result") == "OK":
                            if (set(delta) != {"version", "result", "manifest", "upsert", "removed"}
                                    or delta["manifest"] != target
                                    or not isinstance(delta["upsert"], dict)
                                    or not isinstance(delta["removed"], list)
                                    or any(not matches(GAME, game) for game in delta["removed"])
                                    or len(set(delta["removed"])) != len(delta["removed"])
                                    or not set(delta["removed"]) <= current.games.keys()
                                    or set(delta["removed"]) & delta["upsert"].keys()):
                                raise ValueError("Invalid navigation delta")
                            games = dict(current.games)
                            for game in delta["removed"]:
                                del games[game]
                            games.update(delta["upsert"])
                            index = dict(cached["view"]["index"], games=games)
                            view = publish(dict(version=VERSION, result="OK", storage="UNVERIFIED",
                                                view=dict(manifest=target, index=index)), "DELTA", target)
                        elif delta.get("result") not in ("UNCHANGED", "SNAPSHOT_REQUIRED"):
                            raise ValueError("Unknown navigation delta response")
                    except (ValueError, KeyError, TypeError):
                        print("R32 NAVIGATION_DELTA=REJECTED", flush=True)
                if view is None:
                    response = reply(gateway.navigation_view(current.generation if current else None))
                    if response.get("result") == "UNCHANGED":
                        # Same bytes can be published at a newer revision.
                        if (current is None or response.get("manifest") != target
                                or target["generation"] != current.generation
                                or target["bytes"] != previous["bytes"]):
                            raise ValueError("Unexpected unchanged navigation response")
                        response = dict(version=VERSION, result="OK", storage="UNVERIFIED",
                                        view=dict(manifest=target, index=cached["view"]["index"]))
                    view = publish(response, "SNAPSHOT", target)
            view.native_status_revision = status["native_revision"]
            view.native_status_known = True
            return view
        except ProtocolError as error:
            if error.code == "PROTOCOL_UNAVAILABLE":
                return legacy()
            raise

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
