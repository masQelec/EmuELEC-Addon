"""Install only the addon's already packaged recovery units on a clean host."""

from contextlib import ExitStack
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

from r13.path_trust import TrustedTree

UNIT_DIRECTORY = Path("/storage/.config/system.d")
UNITS = (
    "masqelec-retro-storage.service",
    "var-lib-private-masqelec_retro.mount",
    "masqelec-retro-boot-recovery.service",
    "masqelec-retro-boot-recovery.timer",
)


def add_missing(destination, content):
    missing = {}
    for name in UNITS:
        path = destination / name
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        except FileNotFoundError:
            missing[name] = content[name]
            continue
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_mode & 0o022 or stream.read(16385) != content[name]):
                raise PermissionError("Existe una unidad EmuELEC diferente en el sistema")
    if not missing:
        return False
    with ExitStack() as staged:
        ready = {}
        for name, data in missing.items():
            file = staged.enter_context(NamedTemporaryFile(dir=destination, prefix=".masqelec-"))
            file.write(data)
            file.flush()
            os.fchmod(file.fileno(), 0o644)
            os.fsync(file.fileno())
            ready[name] = file.name
        for name, temp in ready.items():
            os.link(temp, destination / name)
    fd = os.open(destination, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return True


def provision(package, call):
    destination = UNIT_DIRECTORY
    # KodiELEC loads this persistent directory on the next boot.
    if not destination.exists():
        for parent in (destination.parent.parent, destination.parent):
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
                raise PermissionError("Directorio de unidades KodiELEC no verificable")
        destination.mkdir(mode=0o755)
    trust = TrustedTree(destination, ())
    source = TrustedTree(package / "recovery", UNITS)
    with trust.open(), source.open() as (fd, expected):
        content = {}
        for name in UNITS:
            unit = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
            with os.fdopen(unit, "rb") as stream:
                content[name] = stream.read(16385)
            if not 0 < len(content[name]) <= 16384:
                raise ValueError("Unidad EmuELEC inválida")
        source.verify(expected)
        changed = add_missing(destination, content)
    if changed:
        call("systemctl", "daemon-reload")
    timer = UNITS[-1]
    if call("systemctl", "is-enabled", "--quiet", timer, check=False).returncode:
        call("systemctl", "enable", "--now", timer)
    elif call("systemctl", "is-active", "--quiet", timer, check=False).returncode:
        call("systemctl", "start", timer)
