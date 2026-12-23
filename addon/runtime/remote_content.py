"""Read-only ROM admission; never use this policy for executable trust."""
from contextlib import contextmanager
import os
from pathlib import Path
import stat

from path_trust import descriptor_mount, read_mounts

ROOT = Path("/storage/emulators")
from engines import REMOTE_SINGLE_FORMATS as FORMATS
from direct_content import path as declared_path, revision as signed_revision, SINGLE


def remote_path(value, system, *, extended_format=None):
    if not isinstance(value, str) or any(ord(c) < 32 for c in value):
        raise ValueError("Ruta Cloud inválida")
    path = Path(value)
    if not path.is_relative_to(ROOT):
        raise ValueError("Ruta Cloud fuera del almacén autorizado")
    declared_path(str(path.relative_to(ROOT)))
    base = ROOT / "roms" / system
    formats = FORMATS.get(system, ()) if extended_format is None else (
        (extended_format,) if extended_format in SINGLE.get(system, (None, ()))[1] else ())
    if (not path.is_relative_to(base)
            or ".." in path.parts or path.suffix.lower()[1:] not in formats
            or str(path) != value):
        raise ValueError("Ruta Cloud fuera del sistema autorizado")
    return path


def snapshot(fd):
    info = os.fstat(fd)
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def check(fd, mount, length):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_size != length
            or mount.fs != "fuse.rclone" or not mount.readonly
            or descriptor_mount(fd) != mount.mount_id
            or not os.fstatvfs(fd).f_flag & os.ST_RDONLY):
        raise PermissionError("Recurso remoto no acreditado")


@contextmanager
def open_remote(path, system, length, *, extended_format=None):
    path = remote_path(str(path), system, extended_format=extended_format)
    with _opened(path, length) as fd:
        yield fd


@contextmanager
def open_declared(item):
    relative = declared_path(item["path"])
    with _opened(ROOT / str(relative), item["bytes"]) as fd:
        stamp = snapshot(fd)
        if signed_revision(str(relative), stamp[2], stamp[3]) != item["revision"]:
            raise PermissionError("La revisión del recurso Cloud cambió")
        yield fd


@contextmanager
def _opened(path, length):
    mounts = read_mounts()
    rows = [m for m in mounts if m.target == ROOT]
    if len(rows) != 1 or rows[0].root != "/" or rows[0].fs != "fuse.rclone" or not rows[0].readonly:
        raise PermissionError("Montaje GamingCloud no acreditado")
    mount = rows[0]
    fd = os.open(ROOT, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if descriptor_mount(fd) != mount.mount_id:
            raise PermissionError("Montaje GamingCloud cambiado")
        parts = path.relative_to(ROOT).parts
        for index, part in enumerate(parts):
            flags = os.O_PATH | os.O_NOFOLLOW
            if index < len(parts) - 1:
                flags |= os.O_DIRECTORY
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if descriptor_mount(fd) != mount.mount_id:
                raise PermissionError("Submontaje Cloud inesperado")
        check(fd, mount, length)
        yield fd
    finally:
        os.close(fd)


def verify_bound(path, length, identity):
    rows = [m for m in read_mounts() if m.target == path]
    if len(rows) != 1:
        raise PermissionError("Bind remoto no acreditado")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        check(fd, rows[0], length)
        if snapshot(fd) != identity:
            raise PermissionError("Recurso remoto cambiado")
    finally:
        os.close(fd)
