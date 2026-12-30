# SPDX-License-Identifier: GPL-2.0-or-later
"""Descriptor-bound R29 queue journal for the future persistent owner.

The caller supplies an already verified private userdata directory descriptor.
No directory discovery/creation, USB access or worker activation happens here.
"""
from contextlib import contextmanager
import fcntl
import os
import secrets
import stat

from download_queue import MAX_JOURNAL, Queue
from path_trust import descriptor_mount

JOURNAL = "downloads-v1.json"
LOCK = "downloads-v1.lock"
FLAGS = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def _check_file(fd, directory):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
            or descriptor_mount(fd) != descriptor_mount(directory)):
        raise PermissionError("Untrusted download journal file")


def _read(directory, filename=JOURNAL, *, limit=MAX_JOURNAL):
    try:
        fd = os.open(filename, os.O_RDONLY | FLAGS, dir_fd=directory)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        _check_file(stream.fileno(), directory)
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("Invalid download journal size")
    return raw


def _write(directory, raw, filename=JOURNAL):
    name = ".downloads-" + secrets.token_hex(16)
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | FLAGS,
                 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, filename, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(name, dir_fd=directory)
        except FileNotFoundError:
            pass


@contextmanager
def open_queue(directory_fd, *, with_recovery=False):
    """Hold an exclusive process owner lock for the entire queue lifetime."""
    directory = os.dup(directory_fd)
    active = False
    try:
        info = os.fstat(directory)
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o700):
            raise PermissionError("Untrusted download journal directory")
        lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | FLAGS, 0o600,
                       dir_fd=directory)
        try:
            _check_file(lock, directory)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            active = True

            def save(raw):
                if not active:
                    raise RuntimeError("Download journal owner is closed")
                _write(directory, raw)

            queue = Queue(save=save, raw=_read(directory))
            if with_recovery:
                from download_recovery import RecoveryStore
                def check_owner():
                    if not active:
                        raise RuntimeError("Download journal owner is closed")

                def access(filename, raw=None):
                    check_owner()
                    # Large authenticated native trees require larger per-transfer
                    # recovery records, never a larger global queue.
                    import re
                    limit = (8 * 1024**2 if re.fullmatch(r"(?:manifest|recovery)-[0-9a-f]{64}\.json", filename)
                             else MAX_JOURNAL)
                    if raw is None:
                        return _read(directory, filename, limit=limit)
                    if len(raw) > limit:
                        raise ValueError("Recovery record exceeds journal bound")
                    _write(directory, raw, filename)
                yield queue, RecoveryStore(access, check_owner)
            else:
                yield queue
        finally:
            active = False
            os.close(lock)
    finally:
        os.close(directory)
