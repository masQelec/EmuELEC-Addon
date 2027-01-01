"""Bounded opaque transition screen after ES or the game has exited.

No new renderer, service, network or privileges. The frontend receives only
validated phase/count messages from its authenticated supervisor socket.
"""
from array import array
import ctypes
import fcntl
import os
from pathlib import Path
import select
import stat
import struct
import sys
from threading import Event, Thread

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

from splash_handoff import (FB_DEVICE, GET_VARIABLE, GET_FIXED, UNBLANK,
                            Fixed, viewport, write_frame, show as show_splash, read_localized,
                            framebuffer_targets as panel_targets)
from native_i18n import profile_language

PHASES = {"VALIDATING", "CHECKING_CACHE", "FETCHING", "VERIFYING", "COMMITTING", "SQUASHFS_PREPARING"}

MESSAGES = {
    "PREPARING_GAME": "Preparing game...",
    "PREPARING_CLOUD": "Checking Cloud resources...",
    "VALIDATING": "Checking resources...",
    "CHECKING_CACHE": "Checking local resources...",
    "FETCHING": "Preparing game...",
    "VERIFYING": "Verifying integrity...",
    "COMMITTING": "Finalizing preparations...",
    "CANCELLING": "Cancelling...",
    "HANDOFF": "Preparing launch...",
    "VERIFYING_LOCAL": "Verifying local files...",
    "VERIFYING_CONTENT": "Verifying game resources...",
    "LAUNCHING": "Launching game...",
    "SAVING_GAME": "Saving games...",
    "RELEASING_GAME": "Releasing game resources...",
    "RESTORING_CATALOG": "Returning to EmulationStation...",
    "CACHE_ENOSPC": "Insufficient storage space",
    "CACHE_INTEGRITY_FAILED": "Content integrity error",
    "CACHE_PREPARATION_TIMEOUT": "Preparation timed out",
    "CACHE_IO_FAILED": "Read or write error",
    "FAILED": "Could not prepare game",
    "EXECUTION_FAILED": "Game execution failed",
    "RECOVERY_FAILED": "Game recovery pending",
    "USB_REQUIRED": "USB installation required",
    "SQUASHFS_PREPARING": "Preparing Cloud game...",
}

# These labels become pre-rendered BGRA panels, not native ES translations.
SPLASH_MESSAGES = {"handoff": "Starting EmulationStation...", "return": "Returning to Kodi..."}
CANCEL_HINT = "ESC or SELECT to cancel"
ERRORS = {"CACHE_ENOSPC", "CACHE_INTEGRITY_FAILED", "CACHE_PREPARATION_TIMEOUT",
          "CACHE_IO_FAILED", "FAILED", "USB_REQUIRED", "EXECUTION_FAILED", "RECOVERY_FAILED"}
INPUT = struct.Struct("@llHHi")


def dimensions(width, height):
    return width, height // 4


# Numeric-only bitmap, no external process or font dependency during preload.
_DIGITS = {
    "0": ("111","101","101","101","111"), "1": ("010","110","010","010","111"),
    "2": ("111","001","111","100","111"), "3": ("111","001","111","001","111"),
    "4": ("101","101","111","001","001"), "5": ("111","100","111","001","111"),
    "6": ("111","100","111","101","111"), "7": ("111","001","010","010","010"),
    "8": ("111","101","111","101","111"), "9": ("111","101","111","001","111"),
    "/": ("001","001","010","100","100"), ".": ("000","000","000","000","010"),
    "M": ("101","111","111","101","101"), "i": ("010","000","010","010","010"),
    "B": ("110","101","110","101","110"), " ": ("000",) * 5,
}


def squashfs_counts(frame, width, height, verified, required, color):
    def mib(n):
        tenth = n * 10 // (1024**2)
        return f"{tenth // 10}.{tenth % 10}"
    label = f"{mib(min(verified, required))} / {mib(required)} MiB"
    scale = max(1, height // 45)
    x = (width - len(label) * 4 * scale) // 2
    if x < 0:
        return
    y = height // 6
    for char in label:
        for dy, row in enumerate(_DIGITS[char]):
            for dx, bit in enumerate(row):
                if bit == "1":
                    for line in range(scale):
                        offset = ((y + dy * scale + line) * width + x + dx * scale) * 4
                        frame[offset:offset+scale*4] = color * scale
        x += 4 * scale


def panel_frame(image, width, height, progress, palette=None):
    if len(image) != width * height * 4:
        raise ValueError("Panel arcade inválido")
    from pause_theme import bgra, tint_panel
    mutable = tint_panel(image, palette) if palette else bytearray(image)
    if progress is not None and "bytes_verified" in progress:
        total = progress["bytes_required"]
        if total is not None:
            squashfs_counts(mutable, width, height, progress["bytes_verified"], total, b"\xff\xff\xff\xff")
        progress = ({"bytes_total": total, "bytes_ready": min(progress["bytes_verified"], total),
                     "bytes_inflight": 0} if total else None)
    if progress is not None and progress["bytes_total"]:
        done = progress["bytes_ready"] + progress["bytes_inflight"]
        track = width * 4 // 5
        filled = track * done // progress["bytes_total"]
        x = (width - track) // 2
        y = height * 7 // 10
        fill = bgra(palette.focus) if palette else b"\x75\xc9\x29\xff"
        empty = bgra(palette.panel) if palette else b"\x45\x45\x45\xff"
        for line in range(y, y + max(4, height // 24)):
            offset = (line * width + x) * 4
            mutable[offset:offset + track * 4] = (
                fill * filled + empty * (track - filled))
    return mutable


def centered_frame(panel, width, height, palette=None):
    """Compose a full visible opaque viewport from a compact packaged strip."""
    w, h = dimensions(width, height)
    if w != width or len(panel) != w * h * 4:
        raise ValueError("Panel de transición inválido")
    top = (height - h) // 2
    from pause_theme import bgra
    black = bgra(palette.panel) if palette else b"\x00\x00\x00\xff"
    return black * (width * top) + bytes(panel) + black * (width * (height - top - h))


class Display:
    def __init__(self, resources, *, language=None):
        self.resources = resources
        self.language = language or profile_language()
        from pause_theme import runtime_palette
        self.palette = runtime_palette(resources.parent)
        self.last = None
        self.available = True

    def show(self, phase, progress):
        if not self.available or phase not in MESSAGES:
            return
        if progress is not None:
            # Cloud negotiation is NG-only; local/USB NE needs no Cloud module.
            if phase == "SQUASHFS_PREPARING":
                from native_mixed import progress as validate_progress
            else:
                from arcade_cache import validate_progress
            progress = validate_progress(progress)
        key = (phase, progress)
        if key == self.last:
            return
        self.last = key
        try:
            fd = os.open(FB_DEVICE, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
            try:
                info = os.fstat(fd)
                if not stat.S_ISCHR(info.st_mode) or (os.major(info.st_rdev), os.minor(info.st_rdev)) != (29, 0):
                    raise PermissionError("Framebuffer no acreditado")
                variable = array("I", [0] * 40)
                fcntl.ioctl(fd, GET_VARIABLE, variable)
                raw = bytearray(ctypes.sizeof(Fixed))
                fcntl.ioctl(fd, GET_FIXED, raw)
                fixed = Fixed.from_buffer(raw)
                layout = viewport(variable, fixed)
                if fixed.id != b"OSD FB" or not layout:
                    raise PermissionError("Viewport no acreditado")
                width, height, offset, stride = layout
                w, h = dimensions(width, height)
                asset = self.resources / f"arcade-{phase}-{width}x{height}.bgra"
                image = read_localized(asset, w * h * 4, self.language)
                panel = panel_frame(image, w, h, progress, self.palette)
                # Paint an opaque screen, not a translucent overlay or stale
                # game image. Keep the compact assets; compose in memory.
                frame = centered_frame(panel, width, height, self.palette)
                targets = tuple(panel_targets(variable, fixed, layout))
                for target in targets:
                    write_frame(fd, frame, target)
                fcntl.ioctl(fd, UNBLANK, 0)
                print(f"R21 PANEL phase={phase} viewport={width}x{height} pages={len(targets)}", flush=True)
            finally:
                os.close(fd)
        except (OSError, ValueError) as error:
            self.available = False
            print(f"EmuELEC: progreso gráfico no disponible: {error}", flush=True)


class CancelInput:
    """Only during preparation: Escape (keyboard) or BTN_SELECT (gamepad)."""
    def __init__(self, send):
        self.send = send
        self.done = Event()
        self.thread = None

    def start(self):
        if self.thread is None:
            self.thread = Thread(target=self._run, daemon=True)
            self.thread.start()

    def close(self):
        self.done.set()
        if self.thread is not None:
            self.thread.join(1)

    def _run(self):
        fds = []
        try:
            for path in sorted(Path("/dev/input").glob("event*"))[:64]:
                if self.done.is_set():
                    return
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
                    info = os.fstat(fd)
                    if stat.S_ISCHR(info.st_mode) and os.major(info.st_rdev) == 13:
                        fds.append(fd)
                    else:
                        os.close(fd)
                except OSError:
                    continue
            while fds and not self.done.is_set():
                ready, _, _ = select.select(fds, [], [], 0.2)
                for fd in ready:
                    try:
                        data = os.read(fd, INPUT.size * 16)
                        if not data:
                            fds.remove(fd)
                            os.close(fd)
                            continue
                        for _, _, kind, code, value in INPUT.iter_unpack(data):
                            if kind == 1 and code in {1, 314} and value == 1 and not self.done.is_set():
                                self.send()
                                return
                    except (OSError, struct.error):
                        if fd in fds:
                            fds.remove(fd)
                            os.close(fd)
        finally:
            for fd in fds:
                os.close(fd)


if __name__ == "__main__":
    # Called synchronously by the wrapper after wait(ES), before USB commit.
    assets = Path(__file__).absolute().parents[1] / "resources"
    if sys.argv[1:] in (["RETURNING"], ["STARTING"]):
        try:
            if show_splash(assets, returning=sys.argv[1] == "RETURNING", language=profile_language()):
                print("R26 VISUAL " + sys.argv[1] + "_SCREEN", flush=True)
        except (OSError, ValueError) as error:
            print(f"EmuELEC: fondo de retorno no disponible: {error}", flush=True)
    elif len(sys.argv) == 2 and sys.argv[1] in {"PREPARING_GAME", "RESTORING_CATALOG"}:
        Display(assets).show(sys.argv[1], None)
    else:
        sys.exit(2)
