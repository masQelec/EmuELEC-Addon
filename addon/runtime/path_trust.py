"""Path and mount trust for privileged EmuELEC entry points on Linux."""
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat

LOCAL_FILESYSTEMS = {"ext2", "ext3", "ext4", "f2fs", "xfs", "btrfs", "squashfs"}
OPEN_PATH = os.O_PATH | os.O_NOFOLLOW


def unescape(value):
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)


@dataclass(frozen=True)
class Mount:
    mount_id: int
    parent_id: int
    device: str
    root: str
    target: Path
    fs: str
    readonly: bool
    super_readonly: bool


def read_mounts():
    mounts = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        details, _, backend = line.partition(" - ")
        mount, parent, device, root, target, options, *_ = details.split()
        fs, _, super_options = backend.split(maxsplit=2)
        mounts.append(Mount(int(mount), int(parent), device, unescape(root),
                            Path(unescape(target)), fs, "ro" in options.split(","),
                            "ro" in super_options.split(",")))
    return mounts


def descriptor_mount(fd):
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            return int(line.split()[1])
    raise PermissionError("Kernel mount ID unavailable")


class Topology:
    def __init__(self, mounts):
        self.by_id = {mount.mount_id: mount for mount in mounts}
        self.by_target = defaultdict(list)
        for mount in mounts:
            self.by_target[mount.target].append(mount)
        if len(self.by_id) != len(mounts):
            raise PermissionError("Ambiguous mount IDs")

    def check(self, path, mount_id, device, parent, *, package=False):
        mount = self.by_id.get(mount_id)
        here = self.by_target.get(path, [])
        if (mount is None or mount.device != device or mount.fs not in LOCAL_FILESYSTEMS
                or len(here) > 1 or (here and here[0] != mount)):
            raise PermissionError(f"Untrusted mount: {path}")
        if parent is None or parent != mount:
            if (package or mount.target != path or mount.root != "/"
                    or (parent is not None and mount.parent_id != parent.mount_id)
                    or any(other != mount and other.device == mount.device and other.root == "/"
                           for other in self.by_id.values())):
                raise PermissionError(f"Unexpected mount boundary: {path}")
        return mount


def check_node(path, info, mount, *, directory, readonly=False):
    mode = info.st_mode
    if (info.st_uid != 0 or mode & (stat.S_ISUID | stat.S_ISGID)
            or not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode))):
        raise PermissionError(f"Untrusted owner or file type: {path}")
    if mode & 0o022:
        # Keep the R09 allowance for the immutable firmware root inode only.
        if not (path == Path("/") and mount.target == path and mount.root == "/"
                and mount.fs == "squashfs" and mount.readonly and mount.super_readonly and readonly):
            raise PermissionError(f"Writable trust path: {path}")


class TrustedTree:
    def __init__(self, root, paths, *, scan=()):
        self.root = Path(root)
        if not self.root.is_absolute() or ".." in self.root.parts or self.root.anchor != "/":
            raise ValueError("An absolute trust path without traversal is required")
        self.paths = tuple(Path(path) for path in paths)
        if any(path.is_absolute() or not path.parts or ".." in path.parts for path in self.paths):
            raise ValueError("Invalid trusted file path")
        self.scan = tuple(scan)

    @contextmanager
    def open(self):
        topology = Topology(read_mounts())
        snapshot = {}

        def record(fd, path, parent, directory, *, package=False):
            info = os.fstat(fd)
            device = f"{os.major(info.st_dev)}:{os.minor(info.st_dev)}"
            mount = topology.check(path, descriptor_mount(fd), device, parent, package=package)
            readonly = path == Path("/") and bool(os.fstatvfs(fd).f_flag & os.ST_RDONLY)
            check_node(path, info, mount, directory=directory, readonly=readonly)
            # Ignore directory timestamps before the package. Changes to unrelated siblings
            # in /storage or the system namespace must not invalidate an admitted controller.
            revision = () if directory else (info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            snapshot[path] = (mount, info.st_ino, info.st_mode, info.st_uid, info.st_gid, revision)
            return mount

        def inspect(fd, path, parent, *, targets=(), scan=False):
            # One traversal of shared prefixes; do not re-open runtime/lib for
            # every required file. A recursive scan also covers explicit paths.
            branches = defaultdict(list)
            for target in targets:
                branches[target.parts[0]].append(target.parts[1:])
            names = set(branches)
            if scan:
                names.update(name for name in os.listdir(fd) if name != "__pycache__")
            for name in sorted(names):
                child_path = path / name
                child_fd = os.open(name, OPEN_PATH, dir_fd=fd)
                try:
                    directory = stat.S_ISDIR(os.fstat(child_fd).st_mode)
                    mount = record(child_fd, child_path, parent, directory, package=True)
                    required = branches.get(name, ())
                    if any(directory != bool(parts) for parts in required):
                        raise PermissionError(f"Unexpected trusted file type: {child_path}")
                    child_scan = scan and (child_path.parent != self.root or name in self.scan)
                    if directory and (child_scan or required):
                        nested = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=child_fd)
                        try:
                            inspect(nested, child_path, mount, scan=child_scan,
                                    targets=tuple(Path(*parts) for parts in required))
                        finally:
                            os.close(nested)
                finally:
                    os.close(child_fd)

        fd = os.open("/", OPEN_PATH | os.O_DIRECTORY)
        try:
            path = Path("/")
            mount = record(fd, path, None, True)
            for part in self.root.parts[1:]:
                next_fd = os.open(part, OPEN_PATH | os.O_DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = next_fd
                path /= part
                mount = record(fd, path, mount, True, package=path == self.root)
            readable = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
            try:
                inspect(readable, self.root, mount, targets=self.paths, scan=bool(self.scan))
                yield fd, snapshot
            finally:
                os.close(readable)
        finally:
            os.close(fd)

    def verify(self, expected=None):
        with self.open() as (_, current):
            if expected is not None and current != expected:
                raise PermissionError("Trusted installation changed")
            return current
