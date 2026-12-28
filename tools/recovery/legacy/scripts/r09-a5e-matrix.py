"""Supervised physical matrix A–D. This module is invoked only by the gated runner."""
import os
from pathlib import Path
import re
import subprocess
import time

from trace import device_list, profile_options
from supervisor import FRONTEND, SUPERVISOR, SYSTEMD_RUN


def read_sample(path, pattern):
    try:
        return ";".join(re.findall(pattern, path.read_text(), re.M))
    except OSError:
        return ""


def telemetry(pid):
    proc = Path("/proc") / pid
    try:
        fds = sorted({os.readlink(fd) for fd in proc.joinpath("fd").iterdir()
                      if fd.exists() and os.readlink(fd).startswith("/dev/")})
    except OSError:
        fds = []
    memory = read_sample(proc / "smaps_rollup", r"^(?:Pss|Rss): .*")
    if not memory:
        values = read_sample(proc / "smaps", r"^Pss:\s+(\d+) kB").split(";")
        if values and values[0]:
            memory = f"Pss: {sum(map(int, values))} kB"
    status = read_sample(proc / "status", r"^(?:Uid|CapEff|Seccomp|VmRSS):.*")
    stat = read_sample(proc / "stat", r"^.*$")
    gpu = {str(path): read_sample(path, r"^\d+$")
           for path in Path("/sys/class/devfreq").glob("*bifrost*/cur_freq")}
    thermal = {str(path): read_sample(path, r"^\d+$")
               for path in Path("/sys/class/thermal").glob("thermal_zone*/temp")}
    print("SAMPLE", pid, status, memory, "stat=", stat, "fds=", fds, "GPU=", gpu, "thermal=", thermal, flush=True)


def matrix(platform, stage):
    print("HDMI", Path("/sys/class/display/mode").read_text().strip(), flush=True)
    results = []
    for label, budget in [("a", 26), ("b", 30), ("d", 14), ("d", 14), ("d", 14),
                          ("d", 14), ("d", 14), ("c", 48)]:
        platform.check_pvr()
        if platform.kodi_state() != "stopped":
            raise RuntimeError("Kodi reapareció durante la matriz")
        platform.verify_graphics_released()
        print("BEGIN", label, flush=True)
        args = [SYSTEMD_RUN, "--wait", "--pipe", f"--unit={FRONTEND}",
                *profile_options(platform, "b"), f"--property=BindsTo={SUPERVISOR}",
                f"--property=RuntimeMaxSec={budget}s",
                str(stage / "runtime/egl-matrix"), label]
        child = subprocess.Popen(args)
        verified = False
        end = time.monotonic() + budget + 15
        try:
            while child.poll() is None:
                if time.monotonic() > end:
                    raise RuntimeError(f"El límite de {label} no terminó la unidad")
                platform.check_pvr()
                if platform.kodi_state() != "stopped":
                    raise RuntimeError("Kodi reapareció durante la sonda")
                state, pid = platform.unit_status(FRONTEND)
                if state == "active" and pid != "0":
                    if not verified:
                        device_list(FRONTEND, "b")
                        verified = True
                    telemetry(pid)
                time.sleep(1)
            result = platform.property(FRONTEND, "Result")
            print("END", label, child.returncode, result, "policy_observed=", verified, flush=True)
            if result not in {"success", "exit-code", "timeout"} or not verified:
                raise RuntimeError("Fallo crítico o política no observada")
            status = platform.property(FRONTEND, "ExecMainStatus")
            if result == "exit-code" and status != "3":
                raise RuntimeError(f"Fallo EGL en {label}: código {status}")
            results.append((label, result))

        finally:
            platform.stop_frontend()
            platform.call("systemctl", "reset-failed", FRONTEND, check=False)
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)

    if results[0] != ("a", "success") or any(result != "success" for mode, result in results if mode == "d"):
        raise RuntimeError("La presentación sostenida o los procesos nuevos no pasaron")
    print("MATRIX_COMPLETE", results, flush=True)
