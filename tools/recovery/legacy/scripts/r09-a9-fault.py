"""Controlled fault injection scoped to the project's transient frontend service."""
import os
from pathlib import Path
import signal
import time

from supervisor import FRONTEND

CGROUP = Path("/sys/fs/cgroup/systemd/system.slice") / FRONTEND / "cgroup.procs"
ADDON = Path("/storage/.kodi/addons/script.masqelec.retro.prototype")


def victim(executable, pid):
    proc = Path("/proc") / pid
    try:
        start = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
        if (proc / "exe").readlink() != ADDON / "bin" / executable:
            return None
        status = (proc / "status").read_text().splitlines()
        uid = next(line for line in status if line.startswith("Uid:")).split()[1:]
        if not uid or "0" in uid or "2" != next(line for line in status if line.startswith("Seccomp:")).split()[1]:
            return None
        if pid not in CGROUP.read_text().split():
            return None
        return start
    except (OSError, StopIteration, IndexError):
        return None


def inject(platform, target, method):
    executable = {"es": "emulationstation", "ra": "retroarch"}[target]
    sig = {"term": signal.SIGTERM, "kill": signal.SIGKILL}[method]
    deadline = time.monotonic() + 16
    while time.monotonic() < deadline:
        platform.check_pvr()
        if platform.kodi_state() != "stopped":
            raise RuntimeError("Kodi no está detenido")
        try:
            candidates = CGROUP.read_text().split()
        except FileNotFoundError:
            candidates = []
        for pid in candidates:
            start = victim(executable, pid)
            if start is None or start != victim(executable, pid):
                continue
            if target == "es":
                if platform.unit_status(FRONTEND)[1] != pid:
                    raise RuntimeError("EmulationStation no es el MainPID de la unidad")
                platform.call("systemctl", "kill", f"--signal={sig.name}", "--kill-whom=main", FRONTEND)
            else:
                os.kill(int(pid), sig)
            print(f"A9 FAULT {target} {sig.name} pid={pid} start={start}", flush=True)
            return
        time.sleep(0.25)
    raise RuntimeError(f"No se encontró una instancia autorizada de {target}")
