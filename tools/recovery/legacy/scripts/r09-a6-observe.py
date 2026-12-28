"""Read-only evidence for the authorized frontend session."""
import os
from pathlib import Path
import time

BOOT = Path("/proc/sys/kernel/random/boot_id")
GROUP = Path("/sys/fs/cgroup/systemd/system.slice/masqelec-retro-frontend.service/cgroup.procs")
expected = "8973fa59-c620-4f82-ad8d-6ddfe94e048a"


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


deadline = time.monotonic() + 530
seen = False
while time.monotonic() < deadline:
    if read(BOOT) != expected:
        raise SystemExit("boot ID cambió")
    pids = read(GROUP).split()
    if seen and not pids:
        break
    if pids:
        seen = True
        mem = next((line for line in read(Path("/proc/meminfo")).splitlines()
                    if line.startswith("MemAvailable:")), "")
        display = Path("/sys/class/display/mode")
        fb = Path("/sys/class/graphics/fb0")
        temperature = [read(path) for path in sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp"))]
        print("sample", time.monotonic(), mem, "HDMI", read(display), "virtual", read(fb / "virtual_size"),
              "bpp", read(fb / "bits_per_pixel"), "temp_mC", temperature, flush=True)
    for pid in pids:
        proc = Path("/proc", pid)
        if read(proc / "comm") not in {"emulationstatio", "emulationstation", "retroarch"}:
            continue
        data = read(proc / "status")
        memory = read(proc / "smaps_rollup") or read(proc / "smaps")
        pss = sum(int(line.split()[1]) for line in memory.splitlines() if line.startswith("Pss:"))
        paths = []
        try:
            for fd in (proc / "fd").iterdir():
                try:
                    path = os.readlink(fd)
                except OSError:
                    continue
                if path.startswith(("/dev/fb", "/dev/mali", "/dev/snd", "/dev/input")):
                    paths.append(path)
        except OSError:
            pass
        values = [line for line in data.splitlines()
                  if line.startswith(("Name:", "Uid:", "Seccomp:", "CapEff:", "VmRSS:"))]
        ticks = read(proc / "stat").rsplit(")", 1)[-1].split()
        print(pid, "pss_kib", pss, "cpu_user_system_ticks", ticks[11:13], values, sorted(set(paths)), flush=True)
        for status in Path("/proc/asound").glob("card*/pcm*p/sub*/status"):
            pcm = read(status)
            if f"owner_pid   : {pid}" in pcm.splitlines():
                print("PCM", status, pcm.splitlines()[:3], flush=True)
    time.sleep(2)
