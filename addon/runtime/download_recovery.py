# SPDX-License-Identifier: GPL-2.0-or-later
"""Private per-transfer checkpoints and descriptor-bound block writer.

Only a single trusted queue owner may use this API. A Plan must be independently
authenticated again before recovery; a record is not a signature or USB lease.
No IPC, device discovery, worker activation or cleanup of unknown files.
"""
from contextlib import contextmanager
import hashlib
import json
import os
import stat

from download_install import Stage, _directory, _mount, _open_regular, CHUNK
from download_plan import Plan, digest, relative_parts
from download_queue import Job, _unique

BLOCK = 1024 * 1024
EMPTY = hashlib.sha256(b"").hexdigest()


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class RecoveryStore:
    """Opened under the queue owner's existing lock, not a second owner."""
    def __init__(self, access, check_owner):
        self._access = access
        self._check_owner = check_owner
        self._opened = set()

    def open(self, job, plan, *, peak_bytes, reserve_bytes, internal_required_bytes):
        if not isinstance(job, Job) or not isinstance(plan, Plan):
            raise ValueError("Expected admitted job and plan")
        total = sum(f.size for f in plan.files)
        if (job.library, job.game, job.revision, job.total) != (
                plan.library, plan.game, plan.revision, total):
            raise ValueError("Plan does not match job")
        amounts = (peak_bytes, reserve_bytes, internal_required_bytes)
        if any(type(n) is not int or n < 0 or n > 2**63-1 for n in amounts) or peak_bytes < total:
            raise ValueError("Invalid reservation intent")
        filename = "recovery-" + hashlib.sha256(job.transfer_id.encode()).hexdigest() + ".json"
        binding = dict(transfer=job.transfer_id, usb=job.usb_uuid,
                       plan=json.loads(plan.receipt), reservation=list(amounts))
        if filename in self._opened:
            raise RuntimeError("Transfer already opened by this owner")
        raw = self._access(filename)
        if raw is None:
            if job.done or job.epoch:
                raise ValueError("Missing recovery record for dispatched job")
            record = dict(schema=1, binding=binding, stage=None, files={})
            self._access(filename, _encode(record))
        else:
            record = json.loads(raw, object_pairs_hook=_unique)
            if (not isinstance(record, dict) or set(record) != {"schema", "binding", "stage", "files"}
                    or type(record["schema"]) is not int or record["schema"] != 1
                    or _encode(record["binding"]) != _encode(binding)):
                raise ValueError("Recovery binding changed")
        recovery = Recovery(plan, record, lambda value: self._access(filename, _encode(value)),
                            self._check_owner)
        if job.done > recovery.done:
            raise ValueError("Queue progress exceeds durable resource checkpoints")
        self._opened.add(filename)
        return recovery


class Recovery:
    def __init__(self, plan, record, save, check_owner):
        self.plan, self._record, self._save = plan, record, save
        self._check_owner = check_owner
        self._active = False
        self._stage = None
        self._failed = False
        files = record["files"]
        resources = {f.path: f for f in plan.files}
        if not isinstance(files, dict) or not set(files) <= resources.keys():
            raise ValueError("Invalid recovery resources")
        if record["stage"] is None and files:
            raise ValueError("Missing staging binding")
        for path, row in files.items():
            resource = resources[path]
            if (not isinstance(row, dict) or set(row) != {"inode", "offset", "sha256"}
                    or type(row["inode"]) is not int or row["inode"] <= 0
                    or type(row["offset"]) is not int or not 0 <= row["offset"] <= resource.size
                    or not digest(row["sha256"])
                    or row["offset"] == 0 and row["sha256"] != EMPTY
                    or row["offset"] == resource.size and row["sha256"] != resource.sha256):
                raise ValueError("Invalid resource checkpoint")

    @property
    def done(self):
        return sum(row["offset"] for row in self._record["files"].values())

    @property
    def reservation_intent(self):
        return tuple(self._record["binding"]["reservation"])

    @property
    def transfer_id(self):
        return self._record["binding"]["transfer"]

    @property
    def usb_uuid(self):
        return self._record["binding"]["usb"]

    def verify_progress(self, volume_fd, mount, *, usb_uuid, revalidate,
                        folder="roms", common_layout=True, checkpoint=lambda: None):
        """Read-only proof of committed prefixes before rebuilding a write lease.

        The trusted owner must already have authenticated the plan and admitted
        the device for inspection (not capacity). Never create a stage, truncate
        an uncommitted tail, or count an unverified journal offset here.
        """
        self._check_owner()
        if self._failed or self._active or usb_uuid != self.usb_uuid:
            raise PermissionError("Recovery inspection unavailable")
        self._active = True

        def admitted():
            self._check_owner()
            return revalidate()

        try:
            if admitted() is not True:
                raise PermissionError("USB inspection not admitted")
            _mount(volume_fd, mount)
            bound = self._record["stage"]
            if bound is None:
                return 0
            verified = 0
            with Stage(volume_fd, mount, self.plan, revalidate=admitted, folder=folder,
                       common_layout=common_layout, recovery=bound) as stage:
                for resource in self.plan.files:
                    row = self._record["files"].get(resource.path)
                    if row is None:
                        continue
                    checkpoint()
                    stage.guard()
                    parts = relative_parts(resource.path)
                    with _directory(stage.stage, mount, parts[:-1]) as parent:
                        fd = _open_regular(parent, mount, parts[-1])
                        try:
                            before = os.fstat(fd)
                            if (before.st_ino != row["inode"]
                                    or not row["offset"] <= before.st_size <= resource.size):
                                raise ValueError("Recorded partial resource changed")
                            remaining = row["offset"]
                            prefix = hashlib.sha256()
                            while remaining:
                                checkpoint()
                                stage.guard()
                                data = os.read(fd, min(CHUNK, remaining))
                                if not data:
                                    raise ValueError("Recorded partial resource truncated")
                                prefix.update(data)
                                remaining -= len(data)
                            after = os.fstat(fd)
                            # Reopen the current path to reject replaced ancestors,
                            # not only replacement of the final directory entry.
                            with _directory(stage.stage, mount, parts[:-1]) as current_parent:
                                current = os.stat(parts[-1], dir_fd=current_parent,
                                                  follow_symlinks=False)
                                if (os.fstat(current_parent).st_ino != os.fstat(parent).st_ino
                                        or current.st_ino != before.st_ino
                                        or current.st_nlink != 1
                                        or not stat.S_ISREG(current.st_mode)):
                                    raise PermissionError("Recorded partial resource replaced")
                            if (prefix.hexdigest() != row["sha256"]
                                    or (before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                                    != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                                raise ValueError("Recorded partial resource failed verification")
                            verified += row["offset"]
                        finally:
                            os.close(fd)
                stage.guard()
            return verified
        finally:
            self._active = False

    def _commit(self, record):
        try:
            self._save(record)
        except BaseException:
            self._failed = True
            raise
        self._record = record

    @contextmanager
    def open_stage(self, volume_fd, mount, *, usb_uuid, revalidate,
                   folder="roms", common_layout=True):
        if self._failed or self._active or usb_uuid != self._record["binding"]["usb"]:
            raise PermissionError("Recovery owner or volume mismatch")
        self._check_owner()
        self._active = True
        def admitted():
            self._check_owner()
            return revalidate()
        try:
            bound = self._record["stage"]
            with Stage(volume_fd, mount, self.plan, revalidate=admitted, folder=folder,
                       common_layout=common_layout, recovery=bound) as stage:
                if bound is None:
                    # No data is written until the exclusive directory identity
                    # is durable. A crash before this commit leaves an orphan;
                    # never adopt it by scanning USB.
                    self._commit(dict(self._record, stage=[stage.name, stage.identity, list(stage.target)]))
                self._stage = stage
                yield stage
        finally:
            self._stage = None
            self._active = False

    @contextmanager
    def resource(self, stage, path):
        if self._failed or not self._active or getattr(self, "_writer", False):
            raise RuntimeError("No exclusive recovery writer")
        if (stage is not self._stage
                or [stage.name, stage.identity, list(stage.target)] != self._record["stage"]
                or stage.plan != self.plan):
            raise PermissionError("Stage is not the recorded installation")
        resource = next((f for f in self.plan.files if f.path == path), None)
        if resource is None:
            raise ValueError("Resource not in plan")
        self._writer = True
        try:
            stage.guard()
            parts = relative_parts(path)
            row = self._record["files"].get(path)
            with _directory(stage.stage, stage.mount, parts[:-1], create=row is None) as parent:
                flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
                if row is None:
                    flags |= os.O_CREAT | os.O_EXCL
                fd = os.open(parts[-1], flags, 0o644, dir_fd=parent)
                try:
                    info = os.fstat(fd)
                    _mount(fd, stage.mount)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise PermissionError("Untrusted partial resource")
                    if row is None:
                        os.fchmod(fd, 0o644)
                        os.fsync(fd)
                        os.fsync(parent)
                        row = dict(inode=info.st_ino, offset=0, sha256=EMPTY)
                        self._checkpoint(path, row)
                    writer = BlockWriter(self, stage, parent, fd, resource, row)
                    try:
                        yield writer
                    finally:
                        writer.closed = True
                finally:
                    os.close(fd)
        finally:
            self._writer = False

    def _checkpoint(self, path, row):
        self._commit(dict(self._record, files={**self._record["files"], path: row}))


class BlockWriter:
    def __init__(self, recovery, stage, parent, fd, resource, row):
        self.recovery, self.stage, self.parent, self.fd = recovery, stage, parent, fd
        self.resource, self.inode, self.offset = resource, row["inode"], row["offset"]
        self.closed = False
        self.hash = hashlib.sha256()
        info = self._guard()
        if info.st_size < self.offset or info.st_size > resource.size:
            raise ValueError("Partial resource size inconsistent")
        left = self.offset
        while left:
            self._guard()
            data = os.read(fd, min(CHUNK, left))
            if not data:
                raise ValueError("Partial resource truncated")
            self.hash.update(data)
            left -= len(data)
        after = self._guard()
        if (self.hash.hexdigest() != row["sha256"]
                or (info.st_size, info.st_mtime_ns, info.st_ctime_ns)
                != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            raise ValueError("Partial resource prefix corrupted or changed")
        if info.st_size > self.offset:
            # Data beyond the durable checkpoint is not acknowledged.
            os.ftruncate(fd, self.offset)
            os.fsync(fd)
        os.lseek(fd, self.offset, os.SEEK_SET)

    def _guard(self):
        if self.closed or self.recovery._failed:
            raise RuntimeError("Block writer closed or failed")
        self.stage.guard()
        _mount(self.fd, self.stage.mount)
        _mount(self.parent, self.stage.mount)
        info = os.fstat(self.fd)
        parts = relative_parts(self.resource.path)
        with _directory(self.stage.stage, self.stage.mount, parts[:-1]) as current_parent:
            if os.fstat(current_parent).st_ino != os.fstat(self.parent).st_ino:
                raise PermissionError("Partial resource parent changed")
            current = os.stat(parts[-1], dir_fd=current_parent, follow_symlinks=False)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                or info.st_ino != self.inode or current.st_ino != self.inode):
            raise PermissionError("Partial resource identity changed")
        return info

    def append(self, offset, data):
        """Return the durable next offset, never a speculative acknowledgement."""
        if (type(offset) is not int or offset != self.offset or not isinstance(data, bytes)
                or not 0 < len(data) <= BLOCK or offset + len(data) > self.resource.size):
            raise ValueError("Invalid block or offset")
        try:
            if self._guard().st_size != self.offset:
                raise ValueError("Partial resource size changed")
            updated = self.hash.copy()
            updated.update(data)
            next_offset = offset + len(data)
            if next_offset == self.resource.size and updated.hexdigest() != self.resource.sha256:
                raise ValueError("Final resource digest mismatch")
            remaining = memoryview(data)
            while remaining:
                self._guard()
                count = os.write(self.fd, remaining)
                if count <= 0:
                    raise OSError("Short block write")
                remaining = remaining[count:]
            os.fsync(self.fd)
            self._guard()
            self.recovery._checkpoint(self.resource.path, dict(
                inode=self.inode, offset=next_offset, sha256=updated.hexdigest()))
            self.offset, self.hash = next_offset, updated
            return next_offset
        except BaseException:
            self.closed = True
            raise
