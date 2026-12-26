"""Bounded black transition screen after ES or the game has exited.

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
                            Fixed, viewport, write_frame, show as show_splash)

PHASES = {"VALIDATING", "CHECKING_CACHE", "FETCHING", "VERIFYING", "COMMITTING"}

MESSAGES = {
    "PREPARING_GAME": "Preparando juego...",
    "PREPARING_CLOUD": "Comprobando recursos Cloud...",
    "VALIDATING": "Comprobando recursos...",
    "CHECKING_CACHE": "Comprobando recursos locales...",
    "FETCHING": "Preparando juego...",
    "VERIFYING": "Verificando integridad...",
    "COMMITTING": "Finalizando preparativos...",
    "CANCELLING": "Cancelando...",
    "HANDOFF": "Preparando inicio...",
    "VERIFYING_LOCAL": "Verificando archivos locales...",
    "VERIFYING_CONTENT": "Verificando recursos del juego...",
    "LAUNCHING": "Iniciando juego...",
    "SAVING_GAME": "Guardando partidas...",
    "RELEASING_GAME": "Liberando recursos del juego...",
    "RESTORING_CATALOG": "Volviendo a EmulationStation...",
    "CACHE_ENOSPC": "Espacio de almacenamiento insuficiente",
    "CACHE_INTEGRITY_FAILED": "Error de integridad del contenido",
    "CACHE_PREPARATION_TIMEOUT": "Tiempo de espera agotado",
    "CACHE_IO_FAILED": "Error de lectura o escritura",
    "FAILED": "No se pudo preparar el juego",
}

# These labels become pre-rendered BGRA panels, not native ES translations.
SPLASH_MESSAGES = {"handoff": "Iniciando EmulationStation...", "return": "Volviendo a Kodi..."}
CANCEL_HINT = "ESC o SELECT para cancelar"
ERRORS = {"CACHE_ENOSPC", "CACHE_INTEGRITY_FAILED", "CACHE_PREPARATION_TIMEOUT",
          "CACHE_IO_FAILED", "FAILED"}
INPUT = struct.Struct("@llHHi")


def dimensions(width, height):
    return width, height // 4


def panel_frame(image, width, height, progress):
    if len(image) != width * height * 4:
        raise ValueError("Panel arcade inválido")
    mutable = bytearray(image)
    if progress is not None and progress["bytes_total"]:
        done = progress["bytes_ready"] + progress["bytes_inflight"]
        track = width * 4 // 5
        filled = track * done // progress["bytes_total"]
        x = (width - track) // 2
        y = height * 7 // 10
        for line in range(y, y + max(4, height // 24)):
            offset = (line * width + x) * 4
            mutable[offset:offset + track * 4] = (
                b"\x75\xc9\x29\xff" * filled + b"\x45\x45\x45\xff" * (track - filled))
    return mutable


def panel_targets(variable, fixed, layout):
    """Update both exact Amlogic pages if the driver exposes a double buffer.

    Never pan, change video modes, write padding or infer a third page.
    The caller owns graphics only in the gap between ES and the game.
    """
    width, height, offset, stride = layout
    offsets = (offset,)
    if (list(variable[:4]) == [width, height, width, height * 2]
            and variable[4] == 0 and variable[5] in (0, height)
            and stride * height * 2 <= fixed.smem_len):
        offsets = (0, stride * height)
    for page in offsets:
        yield width, height, page, stride


def centered_frame(panel, width, height):
    """Compose a full visible black viewport from a compact packaged strip."""
    w, h = dimensions(width, height)
    if w != width or len(panel) != w * h * 4:
        raise ValueError("Panel de transición inválido")
    top = (height - h) // 2
    black = b"\x00\x00\x00\xff"
    return black * (width * top) + bytes(panel) + black * (width * (height - top - h))


class Display:
    def __init__(self, resources):
        self.resources = resources
        self.last = None
        self.available = True

    def show(self, phase, progress):
        if not self.available or phase not in MESSAGES:
            return
        if progress is not None:
            # Cloud negotiation is NG-only; local/USB NE needs no Cloud module.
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
                with asset.open("rb") as stream:
                    image = stream.read(w * h * 4 + 1)
                panel = panel_frame(image, w, h, progress)
                # Paint an opaque black screen, not a grey overlay or stale
                # game image. Keep the compact assets; compose in memory.
                frame = centered_frame(panel, width, height)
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
    if sys.argv[1:] == ["RETURNING"]:
        try:
            if show_splash(assets, returning=True):
                print("R21 RETURN_SCREEN", flush=True)
        except (OSError, ValueError) as error:
            print(f"EmuELEC: fondo de retorno no disponible: {error}", flush=True)
    elif len(sys.argv) == 2 and sys.argv[1] in {"PREPARING_GAME", "RESTORING_CATALOG"}:
        Display(assets).show(sys.argv[1], None)
    else:
        sys.exit(2)
