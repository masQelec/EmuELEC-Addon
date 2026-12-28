"""Attach only to the uniquely identified, stopped diagnostic. No production policy edits."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ADDON = Path("/storage/.kodi/addons/script.masqelec.retro.prototype")
sys.path.insert(0, str(ADDON / "runtime"))
from supervisor import FRONTEND, SUPERVISOR, Systemd, verify_trusted_install

UNIT = "masqelec-retro-egl-metadata.service"
B_DEVICES = {f"/dev/fb{index}": "rw" for index in (1, 2, 3)}


def profile_options(platform, profile):
    options = platform.runtime_options()
    if profile == "b":
        options += [f"--property=DeviceAllow={path} {access}" for path, access in B_DEVICES.items()]
    return options


CLOSED_DEFAULTS = {
    ("c", "1:3", "rwm"), ("c", "1:5", "rwm"), ("c", "1:7", "rwm"),
    ("c", "1:8", "rwm"), ("c", "1:9", "rwm"), ("c", "5:0", "rwm"),
    ("c", "5:2", "rwm"), ("c", "0:0", "rwm"), ("b", "0:0", "rwm"),
    ("c", "136:*", "rw"),
}


def command(*args, check=True):
    return subprocess.run(args, text=True, capture_output=True, timeout=8, check=check).stdout.strip()


def process_start(pid):
    tail = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return tail[19]


def process_status(pid):
    return dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)


def traced_candidate(unit, probe, mode):
    pid = command("systemctl", "show", "-p", "MainPID", "--value", unit)
    group = command("systemctl", "show", "-p", "ControlGroup", "--value", unit)
    if not pid.isdecimal() or int(pid) <= 1 or group != "/system.slice/" + unit:
        return None
    proc = Path("/proc") / pid
    if proc.joinpath("exe").readlink() != probe:
        return None
    if proc.joinpath("cmdline").read_bytes().split(b"\0")[:-1] != [os.fsencode(probe), mode.encode()]:
        return None
    if pid not in Path("/sys/fs/cgroup/systemd", group.removeprefix("/"), "cgroup.procs").read_text().split():
        return None
    status = process_status(pid)
    if not status["State"].strip().startswith("T") or status["Seccomp"].strip() != "2":
        return None
    if any(field == "0" for field in status["Uid"].split()) or status["TracerPid"].strip() != "0":
        return None
    return pid, process_start(pid)


def wait_candidate(unit, probe, mode):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        try:
            candidate = traced_candidate(unit, probe, mode)
            if candidate:
                return candidate
        except FileNotFoundError:
            pass
        time.sleep(0.1)
    raise RuntimeError("no existe una sonda filtrada y detenida en su cgroup esperado")


def device_list(unit, profile):
    path = Path("/sys/fs/cgroup/devices/system.slice", unit, "devices.list")
    entries = {tuple(line.split()) for line in path.read_text().splitlines() if line}
    print("EFFECTIVE_DEVICES", sorted(entries), flush=True)
    expected = CLOSED_DEFAULTS | {("c", "29:0", "rw"), ("c", "10:53", "rw"),
                                  ("c", "116:*", "rw"), ("c", "13:*", "r")}
    if profile == "b":
        for minor, (name, perms) in enumerate(B_DEVICES.items(), 1):
            n = Path(name).stat().st_rdev
            if (os.major(n), os.minor(n)) != (29, minor):
                raise RuntimeError(f"Identidad inesperada de {name}")
            expected.add(("c", f"29:{minor}", perms))
    if entries != expected:
        raise RuntimeError("DeviceAllow efectivo distinto del perfil esperado")


def attach(unit, probe, mode, profile):

    pid, started = wait_candidate(unit, probe, mode)
    device_list(unit, profile)
    tracer = subprocess.Popen(
        ["/usr/bin/strace", "-f", "-ttt", "-T", "-yy", "-s", "160",
         "-e", "trace=%file,%memory,ioctl,write", "-p", pid],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )
    try:
        until = time.monotonic() + 5
        while time.monotonic() < until:
            if tracer.poll() is not None:
                raise RuntimeError(tracer.stderr.read())
            if (process_start(pid) == started and
                    process_status(pid)["TracerPid"].strip() == str(tracer.pid)):
                os.kill(int(pid), signal.SIGCONT)
                output = tracer.communicate(timeout=18)[1]
                print(output, end="")
                return tracer.returncode
            time.sleep(0.1)
        raise RuntimeError("strace no se adjuntó al PID exacto")
    finally:
        if tracer.poll() is None:
            tracer.terminate()
            tracer.communicate(timeout=4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("mode", choices=("metadata", "egl"))
    parser.add_argument("profile", choices=("a", "b"))
    args = parser.parse_args()
    stage = args.stage.resolve(strict=True)
    if stage.parent != Path("/storage") or not stage.name.startswith(".masqelec-a5c-"):
        raise RuntimeError("ruta de diagnóstico no reservada")
    probe = stage / "runtime" / ("egl-diagnostic-" + args.profile)
    verify_trusted_install(ADDON)
    if args.mode == "egl":
        # Future explicitly authorized supervisor must start this exact probe.
        if Systemd(ADDON).kodi_state() != "stopped":
            raise RuntimeError("Kodi sigue activo; se rechaza el trazado gráfico")
        return attach(FRONTEND, probe, args.mode, args.profile)
    platform = Systemd(ADDON)
    if not platform.kodi_active() or any(platform.unit_status(name)[1] != "0" for name in (SUPERVISOR, FRONTEND)):
        raise RuntimeError("Estado no apto para la prueba de metadatos")
    platform.check_isolation()
    options = profile_options(platform, args.profile)
    try:
        print(command("/usr/bin/systemd-run", "--collect", f"--unit={UNIT}", *options,
                      "--property=RuntimeMaxSec=25s", str(probe), args.mode), flush=True)
        return attach(UNIT, probe, args.mode, args.profile)
    finally:
        if command("systemctl", "show", "-p", "MainPID", "--value", UNIT) not in {"", "0"}:
            command("systemctl", "stop", UNIT)
        print(command("journalctl", "--boot", "--no-pager", "-u", UNIT, "-n", "25"), flush=True)
        if not platform.kodi_active():
            raise RuntimeError("Kodi dejó de estar activo")


if __name__ == "__main__":
    sys.exit(main())
