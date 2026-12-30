# SPDX-License-Identifier: GPL-2.0-or-later
"""Descriptor-bound staging and atomic publication to an admitted USB library.

Only the persistent installer owner may call this module, with a pinned
writable USB descriptor, a revalidation callback, and an authenticated Plan.
No Cloud calls, discovery of arbitrary devices, privilege grants or recursive
cleanup are performed here.
"""
from contextlib import contextmanager, ExitStack
import ctypes
import errno
import hashlib
import os
from pathlib import PurePosixPath
import secrets
import re
import stat

from download_plan import Plan, RECEIPT, MAX_DESCRIPTOR, relative_parts
from path_trust import descriptor_mount
from storage import USB_ALIASES

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
REGULAR = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
CHUNK = 256 * 1024
STAGE_PREFIX = ".masqelec-download-"


def _mount(fd, mount):
    if descriptor_mount(fd) != mount:
        raise PermissionError("USB mount boundary changed")


@contextmanager
def _directory(root, mount, parts, *, create=False):
    with ExitStack() as stack:
        current = root
        _mount(current, mount)
        for name in parts:
            created = False
            if create:
                try:
                    os.mkdir(name, 0o755, dir_fd=current)
                    created = True
                except FileExistsError:
                    pass
            parent_fd = current
            current = os.open(name, DIRECTORY, dir_fd=current)
            stack.callback(os.close, current)
            _mount(current, mount)
            if created:
                os.fchmod(current, 0o755)
                os.fsync(current)
                # Persist the new child entry before using it.
                os.fsync(parent_fd)
        yield current


def _present(root, mount, parts):
    try:
        with _directory(root, mount, parts):
            return True
    except FileNotFoundError:
        return False


def library_parts(root, mount, *, folder, common_layout):
    """Mirror storage.resolve_usb priority; choose common layout on empty USB."""
    if type(common_layout) is not bool:
        raise ValueError("Invalid library preference")
    configured = relative_parts(folder)
    common = ("emulators", "roms")
    legacy = ("roms",)
    if not common_layout:
        choices = (configured,)
    elif configured in {common, legacy}:
        choices = (common, legacy)
    else:
        choices = (configured, common)
    for parts in choices:
        if _present(root, mount, parts):
            return parts
    return choices[0]


def _system_parts(root, mount, roms, system):
    canonical = (*roms, system)
    if _present(root, mount, canonical):
        return canonical
    aliases = [(*roms, alias) for alias in USB_ALIASES.get(system, ())
               if _present(root, mount, (*roms, alias))]
    if len(aliases) > 1:
        raise ValueError("Ambiguous manual platform layout")
    return aliases[0] if aliases else canonical


def _open_regular(directory, mount, name):
    fd = os.open(name, REGULAR, dir_fd=directory)
    try:
        info = os.fstat(fd)
        _mount(fd, mount)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise PermissionError("Untrusted staged resource")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _rename_noreplace(source_dir, source, target_dir, target):
    # The kernel/filesystem must support atomic no-replace semantics. Never
    # fall back to exists()+rename(), which can destroy an existing directory.
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError as error:
        raise OSError(errno.ENOSYS, "Atomic no-replace rename unavailable") from error
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(source_dir, os.fsencode(source), target_dir, os.fsencode(target), 1):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), target)


def _verify_tree(root, mount, plan, *, checkpoint, published=False):
    """Check exact resource closure through pinned descriptors."""
    expected = {plan.parts(f.path): f for f in plan.files}
    directories = plan.directories
    seen_directories = set()
    seen = set()
    receipt_seen = False

    def read_descriptor(name):
        parts = plan.parts(name)
        with _directory(root, mount, parts[:-1]) as parent:
            fd = _open_regular(parent, mount, parts[-1])
            with os.fdopen(fd, "rb") as stream:
                return stream.read(MAX_DESCRIPTOR + 1)

    def walk(fd, prefix):
        nonlocal receipt_seen
        _mount(fd, mount)
        for name in os.listdir(fd):
            checkpoint()
            path = (*prefix, name)
            if path in directories:
                seen_directories.add(path)
                with _directory(fd, mount, (name,)) as child:
                    walk(child, path)
                continue
            if published and path == (RECEIPT,):
                child = _open_regular(fd, mount, name)
                with os.fdopen(child, "rb") as stream:
                    expected_receipt = plan.receipt
                    if stream.read(len(expected_receipt) + 1) != expected_receipt:
                        raise ValueError("Offline receipt differs from authenticated plan")
                receipt_seen = True
                continue
            if path not in expected:
                raise ValueError("Unexpected content in installation")
            resource = expected[path]
            child = _open_regular(fd, mount, name)
            with os.fdopen(child, "rb") as stream:
                before = os.fstat(child)
                if before.st_size != resource.size:
                    raise ValueError("Incomplete installed resource")
                digest = hashlib.sha256()
                remaining = resource.size
                while remaining:
                    checkpoint()
                    data = stream.read(min(CHUNK, remaining))
                    if not data:
                        raise ValueError("Incomplete installed resource")
                    digest.update(data)
                    remaining -= len(data)
                after = os.fstat(child)
                if (stream.read(1) or digest.hexdigest() != resource.sha256
                        or (before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                        != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                    raise ValueError("Installed resource changed or hash mismatch")
            seen.add(path)
        # Published audit is read-only, including on a read-only USB.
        if not published:
            os.fsync(fd)

    walk(root, ())
    if seen != set(expected) or seen_directories != directories or published and not receipt_seen:
        raise ValueError("Missing resources or receipt")
    plan.closure(read_descriptor)


def verify_published(volume_fd, mount, plan, *, revalidate, folder="roms",
                     common_layout=True, checkpoint=lambda: None, expected_identity=None):
    """Reconcile a known authenticated plan after publication or reconnection.

    No USB receipt can independently authorize a Cloud identity. The caller
    authenticates the manifest offline and admits the selected device for
    reading; this function checks the exact receipt and every file anew.
    """
    if not isinstance(plan, Plan) or revalidate() is not True:
        raise PermissionError("Offline installation read admission missing")
    roms = library_parts(volume_fd, mount, folder=folder, common_layout=common_layout)
    target = _system_parts(volume_fd, mount, roms, plan.system)
    with _directory(volume_fd, mount, (*target, plan.directory)) as directory:
        inode = os.fstat(directory).st_ino
        if expected_identity is not None and inode != expected_identity:
            raise PermissionError("Published directory is not the recorded stage")
        _verify_tree(directory, mount, plan, checkpoint=checkpoint, published=True)
        with _directory(volume_fd, mount, (*target, plan.directory)) as current:
            if os.fstat(current).st_ino != inode:
                raise PermissionError("Published directory changed during verification")
    if revalidate() is not True:
        raise PermissionError("Offline installation changed during verification")
    return PurePosixPath(*target, plan.directory, plan.entrypoint)


class Stage:
    """One exclusive staging tree; partial content never enters discovery.

    Stage identity must be recorded by the owner for crash recovery. This
    initial worker retries at whole-resource boundaries while it owns the tree.
    Failure on a lost mount leaves partial files hidden for reconciliation.
    """
    def __init__(self, volume_fd, mount, plan, *, revalidate, folder="roms", common_layout=True, recovery=None):
        if not isinstance(plan, Plan):
            raise ValueError("An admitted installation plan is required")
        self.root = os.dup(volume_fd)
        self.mount = mount
        self.plan = plan
        self.revalidate = revalidate
        self.folder = folder
        self.common_layout = common_layout
        self.stage = None
        self.published = False
        self.recovered = recovery is not None
        self.name = STAGE_PREFIX + secrets.token_hex(16)
        try:
            self.guard()
            self.roms = library_parts(self.root, self.mount, folder=folder,
                                      common_layout=common_layout)
            self.target = _system_parts(self.root, self.mount, self.roms, plan.system)
            if recovery is None:
                # A new staging directory is always exclusive.
                os.mkdir(self.name, 0o700, dir_fd=self.root)
                self.stage = os.open(self.name, DIRECTORY, dir_fd=self.root)
                _mount(self.stage, self.mount)
                self.identity = os.fstat(self.stage).st_ino
                os.fchmod(self.stage, 0o700)
                os.fsync(self.stage)
                os.fsync(self.root)
            else:
                # Only a trusted private recovery record may supply this tuple.
                name, inode, target = recovery
                if (not isinstance(name, str)
                        or not re.fullmatch(STAGE_PREFIX + r"[0-9a-f]{32}", name)
                        or type(inode) is not int or inode <= 0
                        or tuple(target) != self.target):
                    raise PermissionError("Invalid recorded staging identity or layout")
                self.name = name
                self.identity = inode
                self.stage = os.open(name, DIRECTORY, dir_fd=self.root)
                _mount(self.stage, self.mount)
                if os.fstat(self.stage).st_ino != inode:
                    raise PermissionError("Recorded staging inode changed")
                self.guard()
        except BaseException:
            self.close()
            raise

    def guard(self):
        if self.root is None or self.published:
            raise RuntimeError("Stage is closed or already published")
        # The owner checks the selected UUID, device generation, protected
        # media exclusions, reservation and session fence, not user input.
        if self.revalidate() is not True:
            raise PermissionError("USB write admission no longer valid")
        _mount(self.root, self.mount)
        if os.fstatvfs(self.root).f_flag & os.ST_RDONLY:
            raise PermissionError("USB is read-only")
        if self.stage is not None:
            _mount(self.stage, self.mount)
            current = os.stat(self.name, dir_fd=self.root, follow_symlinks=False)
            if not stat.S_ISDIR(current.st_mode) or current.st_ino != self.identity:
                raise PermissionError("Staging directory changed")

    def close(self):
        if self.stage is not None:
            os.close(self.stage)
            self.stage = None
        if self.root is not None:
            os.close(self.root)
            self.root = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def prepare_directories(self, *, checkpoint=lambda: None):
        """Materialize explicitly declared directories under the owned stage.

        For ROM plans this is a no-op. Call only after the stage identity is
        durable, so empty directories are covered by recovery and cancellation.
        """
        for parts in self.plan.explicit_directories:
            checkpoint()
            self.guard()
            with _directory(self.stage, self.mount, parts, create=True):
                pass
        self.guard()

    def write(self, name, stream, *, checkpoint=lambda: None):
        """Stream exactly one declared file; never follow links or overwrite."""
        resource = next((f for f in self.plan.files if f.path == name), None)
        if resource is None:
            raise ValueError("Resource not in installation plan")
        self.guard()
        parts = self.plan.parts(name)
        with _directory(self.stage, self.mount, parts[:-1], create=True) as parent:
            fd = os.open(parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                         os.O_NOFOLLOW | os.O_CLOEXEC, 0o644, dir_fd=parent)
            created = os.fstat(fd)
            try:
                with os.fdopen(fd, "wb") as target:
                    _mount(fd, self.mount)
                    remaining = resource.size
                    digest = hashlib.sha256()
                    while remaining:
                        checkpoint()  # worker stop check before each bounded I/O
                        data = stream.read(min(CHUNK, remaining))
                        if not isinstance(data, bytes) or not data or len(data) > min(CHUNK, remaining):
                            raise ValueError("Resource transfer size mismatch")
                        target.write(data)
                        digest.update(data)
                        remaining -= len(data)
                    checkpoint()
                    if stream.read(1) != b"" or digest.hexdigest() != resource.sha256:
                        raise ValueError("Resource integrity mismatch")
                    target.flush()
                    os.fchmod(fd, 0o644)
                    os.fsync(fd)
            except BaseException:
                # A confirmed pause may discard this worker's incomplete
                # resource and retain the other verified files. If the mount
                # or identity changed, leave hidden staging for reconciliation.
                try:
                    self.guard()
                    current = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
                    _mount(parent, self.mount)
                    if (stat.S_ISREG(current.st_mode) and current.st_nlink == 1
                            and (current.st_dev, current.st_ino) == (created.st_dev, created.st_ino)):
                        os.unlink(parts[-1], dir_fd=parent)
                        os.fsync(parent)
                except (OSError, ValueError, RuntimeError):
                    pass
                raise
            os.fsync(parent)
        self.guard()

    def verify(self, *, checkpoint=lambda: None):
        self.guard()
        _verify_tree(self.stage, self.mount, self.plan, checkpoint=checkpoint)
        self.guard()

    def publish(self, *, checkpoint=lambda: None):
        """Publish the complete ordinary library directory, or fail closed."""
        self.guard()
        # A crash after the receipt fsync but before the atomic rename leaves
        # a hidden installation. Only a recovered, exactly matching receipt
        # and a fresh full-content verification permit retrying publication.
        receipt_exists = False
        if self.recovered:
            try:
                os.stat(RECEIPT, dir_fd=self.stage, follow_symlinks=False)
                receipt_exists = True
            except FileNotFoundError:
                pass
        if receipt_exists:
            _verify_tree(self.stage, self.mount, self.plan, checkpoint=checkpoint, published=True)
        else:
            self.verify(checkpoint=checkpoint)
        # Re-evaluate the exact manual layout before any publication.
        if (library_parts(self.root, self.mount, folder=self.folder, common_layout=self.common_layout) != self.roms
                or _system_parts(self.root, self.mount, self.roms, self.plan.system) != self.target):
            raise PermissionError("Platform directory changed")
        self.guard()
        with _directory(self.root, self.mount, self.target, create=True) as target:
            # Write receipt only after verification, inside the hidden staging
            # tree. It proves nothing by itself; re-admission verifies hashes.
            checkpoint()
            self.guard()
            if not receipt_exists:
                fd = os.open(RECEIPT, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                             os.O_NOFOLLOW | os.O_CLOEXEC, 0o644, dir_fd=self.stage)
                with os.fdopen(fd, "wb") as stream:
                    _mount(fd, self.mount)
                    stream.write(self.plan.receipt)
                    stream.flush()
                    os.fchmod(fd, 0o644)
                    os.fsync(fd)
            else:
                fd = _open_regular(self.stage, self.mount, RECEIPT)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            os.fchmod(self.stage, 0o755)
            os.fsync(self.stage)
            self.guard()
            _rename_noreplace(self.root, self.name, target, self.plan.directory)
            # After rename, even fsync failure is uncertain completion; never
            # attempt a second publication or remove the visible directory.
            self.published = True
            os.fsync(target)
            os.fsync(self.root)
        return PurePosixPath(*self.target, self.plan.directory, self.plan.entrypoint)
