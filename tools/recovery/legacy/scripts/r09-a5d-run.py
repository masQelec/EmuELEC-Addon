"""Authorized A/B diagnostic with production supervisor and independent recovery."""
import hashlib
from pathlib import Path
import signal
import subprocess
import sys
import time

from trace import ADDON, attach, command, profile_options
from supervisor import (FRONTEND, JOURNAL_PATH, LOCK_PATH, SUPERVISOR, SYSTEMD_RUN,
                        Journal, Supervisor, Systemd, interrupted, launch_command,
                        verify_trusted_install)
import activity_gate

STAGE = Path(__file__).resolve().parent
TIMER = "masqelec-retro-a5d-deadline"
BOOT = Path("/proc/sys/kernel/random/boot_id")


class Diagnostic(Systemd):
    def __init__(self, boot, test="trace"):
        super().__init__(ADDON, manual_clearance=True)
        self.boot = boot
        self.test = test

    def preflight(self):
        super().preflight()
        self.verify_window()
        for test in (activity_gate.pvr, activity_gate.cloud, activity_gate.firmware,
                     activity_gate.pad, activity_gate.thermal, activity_gate.storage):
            print(test.__name__, test(), flush=True)

    def verify_window(self):
        if BOOT.read_text().strip() != self.boot:
            raise RuntimeError("boot ID cambió")
        unit = "/org/freedesktop/systemd1/unit/" + TIMER.replace("-", "_2d") + "_2etimer"
        kind, value = command("busctl", "get-property", "org.freedesktop.systemd1", unit,
                              "org.freedesktop.systemd1.Timer", "NextElapseUSecMonotonic").split()
        deadline = int(value) if kind == "t" else 0
        if (self.unit_status(TIMER + ".timer")[0] != "active"
                or deadline / 1e6 - time.monotonic() < 45):
            raise RuntimeError("temporizador independiente sin margen suficiente")

    def start_frontend(self):
        # The supervisor owns the journal, stop/prepare and restoration for both probes.
        self.verify_window()

    def wait_frontend(self):
        if self.test == "frontend":
            self.check_pvr()
            if self.kodi_state() != "stopped":
                raise RuntimeError("Kodi reapareció antes del frontend")
            self.verify_graphics_released()
            installed = ADDON / "runtime/seccomp-launch"
            self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *profile_options(self, "b"),
                      f"--property=BindsTo={SUPERVISOR}", "--property=RuntimeMaxSec=480s",
                      f"--property=BindReadOnlyPaths={STAGE / 'runtime/seccomp-launch'}:{installed}",
                      str(installed), "--frontend")
            return super().wait_frontend()
        if self.test == "perf":
            self.check_pvr()
            if self.kodi_state() != "stopped":
                raise RuntimeError("Kodi reapareció antes de medir")
            self.verify_graphics_released()
            perf = subprocess.run([SYSTEMD_RUN, "--wait", "--pipe", f"--unit={FRONTEND}",
                                   *profile_options(self, "b"), f"--property=BindsTo={SUPERVISOR}",
                                   "--property=RuntimeMaxSec=100s",
                                   str(STAGE / "runtime/perf-launch"), str(STAGE / "runtime/r03-hardware"),
                                   "C", str(ADDON / "lib")], timeout=110)
            if perf.returncode:
                raise RuntimeError("Falló la prueba gráfica o de periféricos sin ptrace")
            return
        for profile in ("a", "b"):
            self.check_pvr()
            if self.kodi_state() != "stopped":
                raise RuntimeError("Kodi reapareció antes de la sonda")
            self.verify_graphics_released()
            probe = STAGE / "runtime" / ("egl-diagnostic-" + profile)
            print("TRACE_BEGIN", profile, flush=True)
            self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *profile_options(self, profile),
                      f"--property=BindsTo={SUPERVISOR}", "--property=RuntimeMaxSec=25s",
                      str(probe), "egl")
            try:
                code = attach(FRONTEND, probe, "egl", profile)
                self.wait_state(FRONTEND, {"inactive", "failed"}, 5)
                result = self.property(FRONTEND, "Result")
                print("TRACE_END", profile, code, result, flush=True)
                if code or (profile == "b" and result != "success"):
                    raise RuntimeError(f"Falló {profile}: {code} {result}")
            finally:
                self.stop_frontend()
                self.call("systemctl", "reset-failed", FRONTEND, check=False)


def main():
    action, boot, *test = sys.argv[1:]
    test = test[0] if test else "trace"
    if test not in {"trace", "perf", "frontend"}:
        raise RuntimeError("prueba desconocida")
    if BOOT.read_text().strip() != boot:
        raise RuntimeError("boot ID inesperado")
    verify_trusted_install(ADDON)
    if action == "run":
        signal.signal(signal.SIGTERM, interrupted)
        signal.signal(signal.SIGINT, interrupted)
        return 0 if Supervisor(Journal(JOURNAL_PATH, LOCK_PATH), Diagnostic(boot, test)).run() else 1
    if action != "launch" or STAGE.parent != Path("/storage") or not STAGE.name.startswith(".masqelec-a5c-"):
        raise RuntimeError("invocación o staging inesperados")
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=STAGE, check=True)
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=ADDON, check=True, stdout=subprocess.DEVNULL)
    if 'version="0.0.6"' not in (ADDON / "addon.xml").read_text():
        raise RuntimeError("versión inesperada")
    for path in (STAGE, *STAGE.rglob("*")):
        info = path.lstat()
        if path.is_symlink() or info.st_uid or info.st_mode & 0o022:
            raise RuntimeError(f"staging no confiable: {path}")
    if not Diagnostic(boot).kodi_active():
        raise RuntimeError("Kodi no está activo")
    platform = Diagnostic(boot)
    for service in (SUPERVISOR, FRONTEND):
        state, pid = platform.unit_status(service)
        if state not in {"inactive", "failed"} or pid != "0":
            raise RuntimeError(f"Unidad en uso: {service}")
        if state == "failed":
            if platform.property(service, "Transient") != "yes":
                raise RuntimeError(f"Unidad fallida no transitoria: {service}")
            command("systemctl", "reset-failed", service)
    for _ in range(20):
        if all(platform.property(unit, "LoadState") == "not-found" for unit in (SUPERVISOR, FRONTEND)):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("Una unidad anterior permanece cargada")
    duration = 550 if test == "frontend" else 180
    command(SYSTEMD_RUN, f"--on-active={duration}s", f"--unit={TIMER}", "--timer-property=AccuracySec=1s",
            "/usr/bin/systemctl", "stop", SUPERVISOR)
    try:
        # ExecStopPost still starts the verified, installed recovery in its own cgroup.
        launch = launch_command(sys.executable, ADDON / "runtime/supervisor.py")
        subprocess.run([*launch[:-5], "--wait", "--pipe", sys.executable, "-B", __file__,
                        "run", boot, test], check=True, timeout=duration + 45)
    finally:
        if Diagnostic(boot).kodi_active():
            command("systemctl", "stop", TIMER + ".timer")
            print("KODI_RECOVERED", flush=True)
        else:
            print("RECOVERY_DEADLINE_REMAINS_ARMED", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
