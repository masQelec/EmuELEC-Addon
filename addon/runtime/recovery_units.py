"""Install only the addon's already packaged recovery units on a clean host."""

from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import stat
import time
from tempfile import NamedTemporaryFile

from path_trust import TrustedTree, descriptor_mount
from profile_storage import CONTROL, MOUNT_UNIT, atomic_write, control_lock, idle, migrate_mount

UNIT_DIRECTORY = Path("/storage/.config/system.d")
UNITS = (
    "masqelec-retro-storage.service",
    "var-lib-private-masqelec_retro.mount",
    "masqelec-retro-boot-recovery.service",
    "masqelec-retro-boot-recovery.timer",
)
BOOT_RECOVERY_UNIT = "masqelec-retro-boot-recovery.service"
# Exact 1.0.14 unit; never overwrite a local customization.
OLD_BOOT_RECOVERY_SHA256 = "9d09354c624b195ee0e0420065ff5b5c0339bc898ba5a72517054e20d2ae0eac"
LAUNCH_FILES = ("seccomp-launch", "retro-kodi-launch", "frontend.sh")
# Fixed paths owned by this package, never inferred from content or filenames
# in a catalogue. Native engine/loader modes have their own receipt gate.
BASE_LAUNCH_PATHS = tuple("runtime/" + name for name in LAUNCH_FILES)
REQUIRED_LAUNCH_PATHS = BASE_LAUNCH_PATHS + (
    "runtime/supervisor.py", "bin/emulationstation", "bin/retroarch",
)
OPTIONAL_LAUNCH_PATHS = (
    "runtime/seccomp-arm64-canary", "vulkan-runtime/retroarch-vulkan",
    "runtime/close-editorial.sh", "runtime/launch-master.sh",
    "ports/chocolate-doom/chocolate-doom",
)


def verify_launch_modes(root_fd, paths=BASE_LAUNCH_PATHS):
    """Restore only fixed, manifest-verified package executable paths."""
    manifest_fd = os.open("SHA256SUMS", os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW,
                          dir_fd=root_fd)
    with os.fdopen(manifest_fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or info.st_mode & 0o7022):
            raise PermissionError("Manifiesto EmuELEC no verificable")
        raw = stream.read(262145)
    if len(raw) > 262144:
        raise ValueError("Manifiesto EmuELEC demasiado grande")
    expected_names = set(paths)
    if not expected_names <= set(REQUIRED_LAUNCH_PATHS + OPTIONAL_LAUNCH_PATHS):
        raise ValueError("Ejecutable EmuELEC no autorizado")
    checksums = {}
    for row in raw.decode("utf-8").splitlines():
        hash_value, _, name = row.partition("  ")
        if name in expected_names:
            if name in checksums:
                raise ValueError("Entrada ejecutable duplicada en el manifiesto")
            checksums[name] = hash_value
    with ExitStack() as stack:
        restore = []
        for name in paths:
            # Keep each directory and file descriptor anchored at the trusted
            # package root; never follow links or cross package mounts.
            parent = root_fd
            parts = Path(name).parts
            for part in parts[:-1]:
                parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                 dir_fd=parent)
                stack.callback(os.close, parent)
                info = os.fstat(parent)
                if (info.st_uid != os.geteuid() or info.st_mode & 0o7022
                        or descriptor_mount(parent) != descriptor_mount(root_fd)):
                    raise PermissionError("Directorio ejecutable EmuELEC no verificable")
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
            stream = stack.enter_context(os.fdopen(fd, "rb"))
            info = os.fstat(fd)
            mode = stat.S_IMODE(info.st_mode)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_nlink != 1 or mode not in {0o644, 0o755}
                    or descriptor_mount(fd) != descriptor_mount(root_fd)
                    or hashlib.file_digest(stream, "sha256").hexdigest() != checksums.get(name)):
                raise PermissionError("Ejecutable EmuELEC sin integridad acreditada: " + name)
            if mode == 0o644:
                restore.append(fd)
        # No modes change until every selected executable has been verified.
        for fd in restore:
            os.fchmod(fd, 0o755)
            os.fsync(fd)


def restore_launch_modes(package):
    paths = REQUIRED_LAUNCH_PATHS + tuple(
        name for name in OPTIONAL_LAUNCH_PATHS if os.path.lexists(package / name))
    with TrustedTree(package, ("SHA256SUMS", *paths)).open() as (root_fd, _):
        verify_launch_modes(root_fd, paths)


def secure_unit_directory(fd, uid, gid):
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or info.st_gid != gid:
        raise PermissionError("Directorio de unidades KodiELEC no verificable")
    mode = stat.S_IMODE(info.st_mode)
    if mode == 0o775:
        os.fchmod(fd, 0o755)
        os.fsync(fd)
    elif mode & 0o7022:
        raise PermissionError("Permisos inesperados en el directorio de unidades KodiELEC")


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


SESSION_UNITS = ("masqelec-retro-game.service", "masqelec-retro-frontend.service",
                 "masqelec-retro-supervisor.service")


def retire_transients(call, units, *, guard=None):
    """Validate all requested units before resetting failures in dependency order."""
    def status(unit):
        reply = call("systemctl", "show", unit, "-p", "LoadState", "-p", "ActiveState",
                     "-p", "MainPID", "-p", "ControlPID", "-p", "FragmentPath",
                     "-p", "Transient", "-p", "Job", check=False)
        fields = dict(line.split("=", 1) for line in reply.stdout.splitlines() if "=" in line)
        if fields.get("LoadState") != "not-found" and (reply.returncode or not fields.get("LoadState")):
            raise RuntimeError(f"No se pudo consultar {unit}")
        return fields

    def loaded_units():
        # Listing does not load the units again while systemd garbage-collects them.
        result = call("systemctl", "list-units", "--all", "--full", "--plain",
                      "--no-legend", "--no-pager", *units)
        return {row.split()[0] for row in result.stdout.splitlines() if row.strip()} & set(units)

    if not loaded_units():
        return
    with (guard() if guard is not None else ExitStack()):
        failed = []
        # First validate the complete dependency chain; do not partially reset an unsafe session.
        for unit in units:
            current = status(unit)
            if current.get("LoadState") == "not-found":
                continue
            if (current.get("ActiveState") not in {"inactive", "failed"}
                    or current.get("Transient") != "yes"
                    or current.get("FragmentPath") != "/run/systemd/transient/" + unit
                    or current.get("MainPID") != "0" or current.get("ControlPID") != "0"
                    or current.get("Job", "") not in {"", "0"}):
                raise RuntimeError(f"No se puede retirar {unit} con seguridad")
            if current["ActiveState"] == "failed":
                failed.append(unit)
        for unit in failed:
            call("systemctl", "reset-failed", unit)
        for _ in range(50):
            remaining = loaded_units()
            if not remaining:
                return
            time.sleep(0.1)
        raise RuntimeError("systemd todavía conserva: " + ", ".join(sorted(remaining)))


def retire_previous_session(call, *, verify_empty):
    """Retire game, frontend and supervisor only after full recovery."""
    from contextlib import contextmanager

    @contextmanager
    def guard():
        with control_lock(CONTROL):
            idle(call, verify_empty)
            yield

    retire_transients(call, SESSION_UNITS, guard=guard)


def migrate_boot_recovery(destination, new_unit, call, *, verify_empty):
    """Update only the known previous service after full idle/recovery checks."""
    path = destination / BOOT_RECOVERY_UNIT

    def checked_bytes():
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_mode & 0o022 or info.st_nlink != 1):
                raise PermissionError("Unidad de recuperación EmuELEC no verificable")
            return stream.read(16385)

    old = checked_bytes()
    if old is None or old == new_unit:
        return
    if hashlib.sha256(old).hexdigest() != OLD_BOOT_RECOVERY_SHA256:
        raise PermissionError("Versión de unidad de recuperación EmuELEC desconocida")
    with control_lock(CONTROL):
        idle(call, verify_empty)
        if checked_bytes() != old:
            raise RuntimeError("La unidad de recuperación cambió durante la migración")
        atomic_write(path, new_unit, 0o644)
        call("systemctl", "daemon-reload")


def provision(package, call, *, verify_empty):
    destination = UNIT_DIRECTORY
    # KodiELEC's existing root:root 0775 directory needs group writes removed
    # before the standard trust check. Other owners, links and modes fail closed.
    with TrustedTree(destination.parent, ()).open() as (parent, _):
        try:
            os.mkdir(destination.name, mode=0o755, dir_fd=parent)
        except FileExistsError:
            pass
        directory = os.open(destination.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            if descriptor_mount(directory) != descriptor_mount(parent):
                raise PermissionError("Montaje de unidades KodiELEC inesperado")
            secure_unit_directory(directory, 0, 0)
        finally:
            os.close(directory)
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
        migrate_mount(destination, content[MOUNT_UNIT], call, verify_empty=verify_empty)
        migrate_boot_recovery(destination, content[BOOT_RECOVERY_UNIT], call,
                              verify_empty=verify_empty)
        changed = add_missing(destination, content)
    if changed:
        call("systemctl", "daemon-reload")
    timer = UNITS[-1]
    if call("systemctl", "is-enabled", "--quiet", timer, check=False).returncode:
        call("systemctl", "enable", "--now", timer)
    elif call("systemctl", "is-active", "--quiet", timer, check=False).returncode:
        call("systemctl", "start", timer)
