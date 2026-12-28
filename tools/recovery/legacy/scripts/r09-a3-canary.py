"""Harmless assertions from inside a disposable unit, then the native canary."""
import ctypes
import errno
import os
from pathlib import Path
import socket
import stat
import sys

stage = Path(sys.argv[1])
data = stage / "data"
run = Path("/run/masqelec-r09a3-runtime")
status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
print("UID/GID", os.getresuid(), os.getresgid(), "groups", os.getgroups(), flush=True)
assert all(n != 0 for n in os.getresuid() + os.getresgid())
for key in ("CapEff", "CapPrm", "CapInh", "CapBnd", "CapAmb"):
    if key in status:
        print(key, status[key].strip(), flush=True)
        assert not int(status[key], 16)
prctl = ctypes.CDLL(None, use_errno=True).prctl
assert prctl(39, 0, 0, 0, 0) == 1
print("NoNewPrivs", prctl(39, 0, 0, 0, 0), "via prctl", flush=True)
for ns in ("mnt", "net"):
    print(ns, os.readlink(f"/proc/self/ns/{ns}"), flush=True)
    assert os.readlink(f"/proc/self/ns/{ns}") != sys.argv[2 if ns == "mnt" else 3]
for path in ("/usr", "/storage", "/run"):
    assert os.statvfs(path).f_flag & os.ST_RDONLY, path
for area in (data, run):
    assert not os.statvfs(area).f_flag & os.ST_RDONLY, area
    proof = area / "write-proof"
    with proof.open("x") as handle:
        handle.write("r09-a3 disposable proof\n")
    proof.unlink()
    print("authorized write", area, flush=True)
for path in ("/flash", "/storage/.update", "/storage/.config", "/storage/.kodi/userdata",
             "/storage/.mnt", "/run/systemd/private", "/run/dbus/system_bus_socket"):
    assert not os.access(path, os.R_OK | os.W_OK), path
    assert not os.access(path, os.R_OK), path
    print("hidden", path, flush=True)
for path in ("/run/systemd/private", "/run/dbus/system_bus_socket"):
    with socket.socket(socket.AF_UNIX) as channel:
        try:
            channel.connect(path)
        except OSError as error:
            assert error.errno in {errno.ENOENT, errno.EPERM, errno.EACCES, errno.ECONNREFUSED}
        else:
            raise AssertionError(f"Administrative socket reachable: {path}")
for line in Path("/proc/self/cgroup").read_text().splitlines():
    _, controllers, path = line.split(":", 2)
    if "devices" in controllers.split(","):
        print("effective devices", Path("/sys/fs/cgroup/devices" + path, "devices.list").read_text(), flush=True)
        break
else:
    raise AssertionError("No accessible v1 devices controller")
for name in os.listdir("/proc/self/fd"):
    if int(name) < 3:
        continue
    try:
        target = os.readlink("/proc/self/fd/" + name)
    except FileNotFoundError:
        continue
    raise AssertionError(f"Inherited descriptor: {name} -> {target}")
print("no extra inherited FDs", flush=True)
fd = os.open("/dev/null", os.O_RDONLY)
os.dup2(fd, 77, inheritable=True)
os.close(fd)
os.execv(stage / "runtime/seccomp-launch", [str(stage / "runtime/seccomp-launch"), "--unit-probe"])
