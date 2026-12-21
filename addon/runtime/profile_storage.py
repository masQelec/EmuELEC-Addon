"""Private persistent profile in Kodi userdata; one-time legacy bind migration."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat
import time
from tempfile import NamedTemporaryFile, TemporaryDirectory

from path_trust import TrustedTree, descriptor_mount, read_mounts

USERDATA = Path("/storage/.kodi/userdata/addon_data/script.emuelec.masqelec")
PROFILE_PARENT = USERDATA / "runtime"
PROFILE_DATA = PROFILE_PARENT / "data"
LEGACY_DATA = Path("/storage/.masqelec-retro/data")
PRIVATE_DATA = Path("/var/lib/private/masqelec_retro")
MOUNT_UNIT = "var-lib-private-masqelec_retro.mount"
STORAGE_UNIT = "masqelec-retro-storage.service"
CONTROL = Path("/run/masqelec-retro-control")
JOURNAL = Path("/storage/.config/masqelec-retro-prototype-supervisor/state.json")
ACTIVE_UNITS = ("masqelec-retro-supervisor.service", "masqelec-retro-frontend.service",
                "masqelec-retro-game.service", "masqelec-retro-recovery.service",
                "masqelec-retro-boot-recovery.service", "masqelec-retro-isolation.service")


def fsync_directory(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data, mode=0o600):
    with NamedTemporaryFile(dir=path.parent, prefix=".profile-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            fsync_directory(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def private_parent():
    with TrustedTree(USERDATA.parent, ()).open():
        USERDATA.mkdir(mode=0o755, exist_ok=True)
    with TrustedTree(USERDATA, ()).open():
        PROFILE_PARENT.mkdir(mode=0o700, exist_ok=True)
    with TrustedTree(PROFILE_PARENT, ()).open():
        if stat.S_IMODE(PROFILE_PARENT.lstat().st_mode) != 0o700:
            raise PermissionError("EmuELEC userdata runtime must be private")


def check_data(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700:
        raise PermissionError(f"Unverified private EmuELEC profile: {path}")
    return info


def profile_snapshot(source):
    """No root traversal through links or through nested mounts."""
    check_data(source)
    if any(mount.target.is_relative_to(source) for mount in read_mounts()):
        raise PermissionError("Unexpected mount inside legacy EmuELEC profile")
    rows = []
    for parent, directories, files in os.walk(source, followlinks=False):
        for path in [Path(parent), *(Path(parent) / name for name in files),
                     *(Path(parent) / name for name in directories if (Path(parent) / name).is_symlink())]:
            info = path.lstat()
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
                raise PermissionError(f"Unsupported private profile entry: {path}")
            rows.append((str(path.relative_to(source)), info.st_ino, info.st_uid, info.st_gid,
                         info.st_mode, info.st_size, info.st_mtime_ns,
                         os.readlink(path) if stat.S_ISLNK(info.st_mode) else None))
    import hashlib
    return hashlib.sha256(json.dumps(sorted(rows), ensure_ascii=True).encode()).hexdigest()


def copy_legacy(source, target, pending):
    """Keep the original tree untouched for rollback; publish the copy atomically."""
    stamp = profile_snapshot(source)
    if os.path.lexists(target):
        info = check_data(target)
        if pending.is_file() and not pending.is_symlink():
            record = json.loads(pending.read_text())
            if record == {"legacy": stamp, "inode": info.st_ino, "device": info.st_dev}:
                return
        # The new storage setup may have created an empty root-owned directory.
        if (info.st_uid, info.st_gid) != (0, 0) or any(target.iterdir()):
            raise RuntimeError("Both EmuELEC profiles contain data; migration stopped")
        target.rmdir()
    with TemporaryDirectory(dir=target.parent, prefix=".migration-") as work:
        staged = Path(work) / "data"
        shutil.copytree(source, staged, symlinks=True)
        for parent, directories, files in os.walk(staged, topdown=False, followlinks=False):
            for path in [*(Path(parent) / name for name in (*directories, *files)), Path(parent)]:
                original = source / path.relative_to(staged)
                info = original.lstat()
                if os.geteuid() == 0:
                    os.chown(path, info.st_uid, info.st_gid, follow_symlinks=False)
                if not stat.S_ISLNK(info.st_mode):
                    shutil.copystat(original, path, follow_symlinks=False)
                    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
        if profile_snapshot(source) != stamp:
            raise RuntimeError("Legacy EmuELEC profile changed during migration")
        info = staged.lstat()
        atomic_write(pending, json.dumps({"legacy": stamp, "inode": info.st_ino,
                                          "device": info.st_dev}).encode())
        staged.rename(target)
        fsync_directory(target.parent)


def unit_state(call, unit):
    value = call("systemctl", "show", unit, "-p", "ActiveState", "--value", check=False)
    return value.stdout.strip()


def idle(call, verify_empty=None):
    if any(unit_state(call, unit) not in {"inactive", "failed"} for unit in ACTIVE_UNITS):
        raise RuntimeError("EmuELEC migration requires all gaming and recovery units inactive")
    if verify_empty is not None:
        for unit in ACTIVE_UNITS:
            verify_empty("/system.slice/" + unit)
    if unit_state(call, "kodi.service") != "active":
        raise RuntimeError("Kodi must be active before migrating EmuELEC userdata")
    if JOURNAL.exists():
        state = json.loads(JOURNAL.read_text())
        if state.get("restore_pending") is not False or state.get("cloud_session") or state.get("mixed_reservation"):
            raise RuntimeError("An EmuELEC recovery transaction is pending")


@contextmanager
def control_lock(control, name="session.lock", *, wait=0):
    """The volatile lock lives on /run, not on the trusted package filesystem."""
    if name not in {"session.lock", "editorial.lock", "launch.lock"}:
        raise ValueError("Unknown control lock")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(control.parent, flags)
    try:
        info = os.fstat(parent)
        if info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise PermissionError("Untrusted EmuELEC control parent")
        directory = os.open(control.name, flags, dir_fd=parent)
        try:
            info = os.fstat(directory)
            if (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700
                    or descriptor_mount(directory) != descriptor_mount(parent)):
                raise PermissionError("Untrusted EmuELEC control directory")
            fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW |
                         os.O_NONBLOCK, 0o600, dir_fd=directory)
            try:
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                        or info.st_mode & 0o022 or info.st_nlink != 1
                        or descriptor_mount(fd) != descriptor_mount(directory)):
                    raise PermissionError("Untrusted EmuELEC session lock")
                deadline = time.monotonic() + wait
                while True:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.1)
                yield
            finally:
                os.close(fd)
        finally:
            os.close(directory)
    finally:
        os.close(parent)


def private_mount():
    # Path.is_mount() cannot reliably identify same-device bind mounts.
    rows = [row for row in read_mounts() if row.target == PRIVATE_DATA]
    if len(rows) > 1:
        raise PermissionError("Stacked EmuELEC private mounts")
    return rows[0] if rows else None


def migrate_mount(destination, new_unit, call, *, verify_empty):
    """Upgrade only the exact old unit; never touch any Cloud or Kodi unit."""
    path = destination / MOUNT_UNIT
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        old = None
    else:
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise PermissionError("Unverified EmuELEC mount unit")
            old = stream.read(16385)
    expected_old = new_unit.replace(str(PROFILE_PARENT).encode(), str(LEGACY_DATA.parent).encode())
    if old not in (None, expected_old, new_unit):
        raise PermissionError("Existing EmuELEC mount unit differs from the known versions")
    pending = PROFILE_PARENT / ".legacy-profile-pending"
    if old == new_unit and not pending.exists():
        return
    if old is None and not os.path.lexists(LEGACY_DATA) and not pending.exists():
        return  # Fresh installation: normal provisioning handles it.
    with control_lock(CONTROL):
        idle(call, verify_empty)
        private_parent()
        if old != new_unit:
            mount_state = unit_state(call, MOUNT_UNIT)
            if mount_state == "active":
                if private_mount() is None or not PRIVATE_DATA.samefile(LEGACY_DATA):
                    raise PermissionError("Unexpected legacy EmuELEC mount source")
                call("systemctl", "stop", MOUNT_UNIT)
            elif mount_state not in {"inactive", "failed"}:
                raise RuntimeError("EmuELEC mount is in transition")
            if private_mount() is not None:
                raise RuntimeError("Legacy EmuELEC bind did not detach")
            storage_state = unit_state(call, STORAGE_UNIT)
            if storage_state == "active":
                call("systemctl", "stop", STORAGE_UNIT)
            elif storage_state not in {"inactive", "failed"}:
                raise RuntimeError("EmuELEC storage is in transition")
            if os.path.lexists(LEGACY_DATA):
                with TrustedTree(LEGACY_DATA.parent, ()).open():
                    copy_legacy(LEGACY_DATA, PROFILE_DATA, pending)
            atomic_write(path, new_unit, 0o644)
        else:
            check_data(PROFILE_DATA)
            if private_mount() is not None and not PRIVATE_DATA.samefile(PROFILE_DATA):
                raise PermissionError("Unexpected EmuELEC bind after migration")
        call("systemctl", "daemon-reload")
        pending.unlink(missing_ok=True)
        fsync_directory(PROFILE_PARENT)
