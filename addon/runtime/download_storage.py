# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only inventory for R29. Never grants permission to install."""
from collections import Counter
from dataclasses import dataclass
import os
from pathlib import Path

from storage import (IDENTITY, SUPPORTED, absolute_local, volume_mounts,
                     observed_mounts, observed_block_devices)


@dataclass(frozen=True)
class Volume:
    uuid: str
    root: Path
    mount_id: int
    filesystem: str
    total: int
    used: int
    free: int
    readonly: bool


def capacity(path):
    info = os.statvfs(path)
    unit = info.f_frsize or info.f_bsize
    return (info.f_blocks * unit,
            (info.f_blocks - info.f_bfree) * unit,
            info.f_bavail * unit)


def inventory(devices, mounts, *, capacity_reader=capacity):
    """Consume only devices admitted by storage.observed_block_devices.

    Ambiguous UUIDs or mount aliases are excluded, not guessed.
    No ROM directory is required. This is not a write authorization.
    """
    devices = tuple(devices)
    mounts = tuple(mounts)
    counts = Counter(d.get("uuid") for d in devices)
    result = []
    for device in devices:
        uuid = device.get("uuid")
        if (device.get("tran") != "usb" or not isinstance(uuid, str)
                or not IDENTITY.fullmatch(uuid) or counts[uuid] != 1):
            continue
        candidates = volume_mounts(device["path"], device.get("block_number"), mounts)
        if len(candidates) != 1:
            continue
        mount = candidates[0]
        if (mount.fs not in SUPPORTED or mount.mount_id <= 0
                or mount.root in {Path("/"), Path("/storage"), Path("/flash")}
                or mount.root.is_relative_to(Path("/flash"))
                or sum(m.root == mount.root for m in mounts) != 1):
            continue
        try:
            root = absolute_local(mount.root)
            total, used, free = capacity_reader(root)
        except (OSError, ValueError):
            continue
        if not (0 <= used <= total and 0 <= free <= total - used):
            continue
        result.append(Volume(uuid, root, mount.mount_id, mount.fs,
                             total, used, free, mount.readonly))
    return tuple(sorted(result, key=lambda volume: volume.uuid))


def internal_capacity(mounts, *, root=Path("/storage"), capacity_reader=capacity):
    """Report internal capacity only; internal downloads are not enabled."""
    root = Path(root)
    candidates = [m for m in mounts if m.root == root]
    if len(candidates) != 1:
        return None
    mount = candidates[0]
    if mount.fs not in SUPPORTED - {"fuseblk"} or mount.mount_id <= 0:
        return None
    try:
        total, used, free = capacity_reader(absolute_local(root))
    except (OSError, ValueError):
        return None
    if not (0 <= used <= total and 0 <= free <= total - used):
        return None
    return Volume("internal", root, mount.mount_id, mount.fs,
                  total, used, free, mount.readonly)


def live_inventory(*, protection=None):
    """Use one mount snapshot and the existing system disk protection."""
    mounts = observed_mounts()
    devices = observed_block_devices(mounts=mounts, protection=protection)
    return {"internal": internal_capacity(mounts),
            "usb": inventory(devices, mounts)}


def destination_check(volume, *, file_sizes, peak_bytes, reserve_bytes,
                      reserved_bytes, internal, internal_required_bytes, verified_bytes=0):
    """Advisory preflight; caller must use verified manifest sizes.

    Reservation accounting and mount revalidation belong to the installer.
    Unknown sizes fail closed. No implicit reserve thresholds. Only the trusted
    recovery inspector may supply verified_bytes; never use queue progress.
    """
    quantities = (peak_bytes, reserve_bytes, reserved_bytes,
                  internal_required_bytes, verified_bytes)
    if any(type(n) is not int or n < 0 for n in quantities):
        return "UNKNOWN_SIZE"
    if file_sizes is None:
        return "UNKNOWN_SIZE"
    try:
        sizes = tuple(file_sizes)
    except TypeError:
        return "UNKNOWN_SIZE"
    if not sizes or any(type(n) is not int or n < 0 for n in sizes):
        return "UNKNOWN_SIZE"
    if peak_bytes < sum(sizes) or verified_bytes > sum(sizes):
        return "INVALID_PEAK_SIZE"
    if volume.uuid == "internal":
        return "INTERNAL_DISABLED"
    if volume.readonly:
        return "READ_ONLY"
    if volume.filesystem not in SUPPORTED:
        return "UNSUPPORTED_FILESYSTEM"
    if volume.filesystem == "vfat" and any(n > 4294967295 for n in sizes):
        return "FILE_TOO_LARGE"
    if peak_bytes - verified_bytes + reserve_bytes + reserved_bytes > volume.free:
        return "INSUFFICIENT_SPACE"
    if internal is None or internal.readonly or internal.free < internal_required_bytes:
        return "INSUFFICIENT_INTERNAL_SPACE"
    return "PREFLIGHT_OK"


def native_capacity(plan, volume, fsinfo):
    """Conservative native tree admission estimate on an already pinned USB.

    Call with os.fstatvfs(volume_fd) from the trusted owner, not user-supplied
    capacity. Returns bytes, inodes and a reason; this does not reserve anything.
    Only ext4 is supported by the existing native USB runtime. Use the existing
    Reservations ledger for these bytes and revalidate the inode budget too.
    """
    from download_plan import NativePlan
    if not isinstance(plan, NativePlan):
        raise ValueError("An authenticated native plan is required")
    if volume.uuid == "internal":
        return 0, 0, "INTERNAL_DISABLED"
    if volume.readonly or fsinfo.f_flag & os.ST_RDONLY:
        return 0, 0, "READ_ONLY"
    if volume.filesystem != "ext4":
        return 0, 0, "NATIVE_REQUIRES_EXT4"
    unit = fsinfo.f_frsize or fsinfo.f_bsize
    if type(unit) is not int or not 512 <= unit <= 65536 or unit & (unit-1):
        return 0, 0, "UNKNOWN_SIZE"
    rounded = lambda length: (length + unit - 1) // unit * unit
    # Include allocation rounding, a block per node for conservative directory
    # growth, receipt and layout ancestors, plus a bounded metadata margin.
    nodes = len(plan.files) + len(plan.directories) + 32
    required = (sum(rounded(f.size) for f in plan.files) + nodes * unit
                + rounded(len(plan.receipt)) + 2 * 1024**2)
    if fsinfo.f_favail < nodes:
        return required, nodes, "INSUFFICIENT_INODES"
    if min(volume.free, fsinfo.f_bavail * unit) < required:
        return required, nodes, "INSUFFICIENT_SPACE"
    return required, nodes, "PREFLIGHT_OK"
