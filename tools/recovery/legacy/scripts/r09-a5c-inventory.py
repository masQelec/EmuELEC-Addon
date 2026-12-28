"""Read-only inventory. Never opens a device node or reads process descriptors."""
import glob
import grp
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess

def show(*args):
    done = subprocess.run(args, text=True, capture_output=True, timeout=6)
    print(done.stdout.strip())
    if done.returncode:
        print(f"{args[0]} rc={done.returncode}: {done.stderr.strip()}")

def text(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""

show("uname", "-srm")
print(text("/etc/os-release"))
print("BOOT_ID", text("/proc/sys/kernel/random/boot_id"))
for service in ("kodi.service", "service.tvheadend43.service", "bluetooth.service",
                "masqelec-retro-frontend.service"):
    show("systemctl", "show", "-p", "Id", "-p", "ActiveState", "-p", "MainPID", "-p", "ControlGroup", service)
print("STRACE", shutil.which("strace"))
if shutil.which("strace"):
    show("strace", "-V")
print("PROC_FB", text("/proc/fb"))
print("PROC_DEVICES\n"+text("/proc/devices"))
print("VIDEO", text("/sys/class/display/mode"))
print("ASOUND_CARDS", text("/proc/asound/cards"))
print("ASOUND_PCM", text("/proc/asound/pcm"))
print("THERMAL", [(p.name, text(p/"type"), text(p/"temp")) for p in Path("/sys/class/thermal").glob("thermal_zone*")])

paths = sorted({p for pattern in ("/dev/fb*", "/dev/mali*", "/dev/dri/*", "/dev/am*",
                                    "/dev/dma_heap/*", "/dev/ion", "/dev/snd/*", "/dev/input/event*",
                                    "/dev/hidraw*") for p in glob.glob(pattern)})
for name in paths:
    p = Path(name)
    mode = p.lstat().st_mode
    if stat.S_ISDIR(mode):
        continue
    alias = os.readlink(name) if stat.S_ISLNK(mode) else "-"
    attrs = p.stat()
    major, minor = os.major(attrs.st_rdev), os.minor(attrs.st_rdev)
    kind = "char" if stat.S_ISCHR(attrs.st_mode) else "block" if stat.S_ISBLK(attrs.st_mode) else "other"
    sysfs = Path(f"/sys/dev/{kind}/{major}:{minor}")
    evidence = text(sysfs / "uevent").splitlines()
    properties = ";".join(field for field in evidence
                          if field.startswith(("DEVNAME=", "DEVTYPE=", "DRIVER=")))
    print("NODE", name, kind, f"{major}:{minor}", oct(stat.S_IMODE(attrs.st_mode)),
          f"{pwd.getpwuid(attrs.st_uid).pw_name}:{grp.getgrgid(attrs.st_gid).gr_name}",
          f"link={alias} sysfs={sysfs.resolve() if sysfs.exists() else '-'} {properties}")
for p in sorted(Path("/sys/class/graphics").glob("*")):
    details = {key: text(p/key) for key in ("name", "dev", "bits_per_pixel", "virtual_size", "modes")}
    print("SYS_GRAPHICS", p, p.resolve(), details)
for p in Path("/sys/class/input").glob("event*"):
    d = p/"device"
    print("EVDEV", p.name, text(d/"name"), text(d/"id/bustype"), text(d/"id/vendor"), text(d/"id/product"))
for p in sorted(Path("/usr/lib").glob("libMali*.so*")):
    print("MALI", p.name, p.resolve(), p.stat().st_size)
for p in ("/usr/lib/libEGL.so", "/usr/lib/libGLESv2.so"):
    print("GL", p, Path(p).resolve())
group = Path("/sys/fs/cgroup/systemd/system.slice/kodi.service/cgroup.procs")
for pid in text(group).split():
    if text(f"/proc/{pid}/comm") != "kodi.bin":
        continue
    for fd in sorted(Path(f"/proc/{pid}/fd").iterdir()):
        try:
            dest = fd.readlink()
        except FileNotFoundError:
            continue
        if not str(dest).startswith("/dev/"):
            continue
        metadata = text(f"/proc/{pid}/fdinfo/{fd.name}")
        raw = re.search(r"^flags:\s+(\d+)", metadata, re.M)
        access = {0: "RDONLY", 1: "WRONLY", 2: "RDWR"}.get(int(raw[1], 8) & 3) if raw else None
        print("KODI_FD", pid, fd.name, dest, access, raw[1] if raw else "-")
