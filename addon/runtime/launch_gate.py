"""One launch request exchanged between the Kodi UI and its independent supervisor."""

import json
import os
from pathlib import Path
import re
import secrets
import stat
import time

CONTROL = Path("/run/masqelec-retro-control")
LAUNCH_ID = re.compile(r"[0-9a-f]{32}")


class LaunchCancelled(Exception):
    pass


class LaunchGate:
    def __init__(self, identity, control=CONTROL):
        if not LAUNCH_ID.fullmatch(identity):
            raise ValueError("Identidad de inicio inválida")
        self.identity = identity
        self.directory = control / ("ui-" + identity)
        for directory in (control, self.directory):
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError("Directorio de inicio no verificable")

    @classmethod
    def create(cls, control=CONTROL):
        control.mkdir(mode=0o700, exist_ok=True)
        info = control.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Directorio de inicio no verificable")
        identity = secrets.token_hex(16)
        (control / ("ui-" + identity)).mkdir(mode=0o700)
        return cls(identity, control)

    def publish(self, phase, **fields):
        stage = self.directory / "stage"
        temp = stage.with_suffix(".tmp")
        temp.write_text(json.dumps({"phase": phase, **fields}), encoding="utf-8")
        temp.replace(stage)

    def stage(self):
        try:
            return json.loads((self.directory / "stage").read_bytes())
        except FileNotFoundError:
            return {}

    def answer(self, decision):
        if decision not in {"ready", "cancel", "playback", "recording", "pvr-unknown"}:
            raise ValueError("Decisión de inicio inválida")
        path = self.directory / "decision"
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(decision + "\n")
        return True

    def decision(self):
        try:
            return (self.directory / "decision").read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return ""

    def handoff_ready(self):
        """Kodi has submitted the final transition (or retained its progress)."""
        path = self.directory / "handoff"
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            return False
        os.close(fd)
        return True

    def await_handoff(self, timeout=5):
        """Never stop Kodi before the UI has handled the transition request."""
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            if (self.directory / "handoff").is_file():
                return
            time.sleep(0.05)
        raise OSError("Kodi no confirmó la transición de pantalla")

    def check_cancelled(self):
        if self.decision() == "cancel":
            raise LaunchCancelled("Inicio cancelado")

    def await_media(self, pvr_active, timeout=10):
        self.check_cancelled()
        self.publish("MEDIA_GATE", pvr_active=pvr_active)
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            decision = self.decision()
            if decision == "ready":
                return
            if decision == "cancel":
                raise LaunchCancelled("Inicio cancelado")
            if decision in {"playback", "recording", "pvr-unknown"}:
                self.publish("BLOCKED", reason=decision)
                raise LaunchCancelled("Reproducción o grabación impide el inicio")
            time.sleep(0.05)
        raise OSError("Kodi no acreditó el estado de reproducción y PVR")


def prune_failed_setup(control, current, *, now=None):
    """Prune only aged, terminal setup failures containing exactly a stage file."""
    from path_trust import read_mounts

    control = Path(control)
    info = control.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        return
    now = time.time() if now is None else now
    mounts = read_mounts()
    for path in control.glob("ui-*"):
        identity = path.name[3:]
        if identity == current or not LAUNCH_ID.fullmatch(identity):
            continue
        try:
            info = path.lstat()
            stage = path / "stage"
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o700
                    or any(m.target.is_relative_to(path) for m in mounts)
                    or set(path.iterdir()) != {stage}):
                continue
            with os.fdopen(os.open(stage, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
                info = os.fstat(stream.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                        or info.st_mode & 0o022 or info.st_nlink != 1
                        or now - info.st_mtime < 600
                        or json.loads(stream.read(4096)) != {"phase": "RECOVERY_SETUP_FAILED"}):
                    continue
            stage.unlink()
            path.rmdir()
        except (OSError, ValueError, RecursionError):
            # Unexpected or newly changed state is not ours to remove.
            continue
