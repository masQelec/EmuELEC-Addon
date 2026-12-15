"""Resolve existing local and USB sources without mounting or scanning the provider."""
from collections import Counter
from dataclasses import dataclass
import fcntl
import json
from pathlib import Path
import re
import stat
import subprocess

from .master import durable_replace

LOCAL_DEFAULT = Path("/storage/roms")
SUPPORTED = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "vfat", "exfat", "ntfs", "ntfs3", "fuseblk"}
IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")


@dataclass(frozen=True)
class Mount:
    device: str
    root: Path
    fs: str
    readonly: bool


@dataclass(frozen=True)
class Source:
    identity: str
    roms: Path
    readonly: bool


def absolute_local(path):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Invalid local ROM directory")
    for entry in (*reversed(path.parents), path):
        if not stat.S_ISDIR(entry.lstat().st_mode):
            raise ValueError("Invalid local ROM directory")
    return path


def local_source(path=LOCAL_DEFAULT, *, mounts):
    # Pick the deepest observed mount, never blindly traverse a FUSE/OneDrive tree.
    mount = max((item for item in mounts if Path(path).is_relative_to(item.root)),
                key=lambda item: len(item.root.parts), default=None)
    if mount is None or mount.fs not in SUPPORTED - {"fuseblk"}:
        raise ValueError("ROM directory is outside supported local storage")
    return Source("local", absolute_local(path), mount.readonly)


def resolve_usb(devices, mounts, *, enabled, selectors=(), folder="roms"):
    if not enabled:
        return ()
    subdir = Path(folder)
    if not folder or subdir.is_absolute() or ".." in subdir.parts:
        raise ValueError("Invalid USB ROM subdirectory")
    matches = {}

    def walk(entries, usb=False):
        for device in entries:
            is_usb = device.get("tran") == "usb" or usb and device.get("type") == "part"
            if is_usb and device.get("type") in {"disk", "part"}:
                matches[device["path"]] = device
            walk(device.get("children") or (), is_usb)

    walk(devices)
    identities = {dev: item.get("uuid") or item.get("partuuid") for dev, item in matches.items()}
    duplicates = Counter(identities.values())
    selected = selectors or tuple({"device": name} for name in sorted(matches))
    sources = {}
    for selector in selected:
        uuid = selector.get("uuid")
        device = selector.get("device")
        if uuid and not device:
            items = [name for name, value in identities.items() if value == uuid]
            device = items[0] if len(items) == 1 else None
        if not device or device not in identities or uuid and identities[device] != uuid:
            continue
        identity = selector.get("id")
        found = identities[device]
        if identity is None:
            if not found or duplicates[found] != 1 or not IDENTITY.fullmatch(found):
                continue
            identity = found
        elif not IDENTITY.fullmatch(identity):
            raise ValueError("Invalid configured source identity")
        candidates = [m for m in mounts if m.device == device and m.fs in SUPPORTED]
        if len(candidates) != 1:
            continue
        mount, = candidates
        path = mount.root / subdir
        try:
            root = absolute_local(path)
        except (ValueError, FileNotFoundError):
            continue
        if any(other.root != mount.root and root.is_relative_to(other.root)
               and other.root.is_relative_to(mount.root) for other in mounts):
            continue
        if identity in sources and sources[identity].roms != root:
            raise ValueError("Ambiguous configured USB identity")
        sources[identity] = Source("usb-" + identity, root, mount.readonly)
    return tuple(sources.values())


def observed_block_devices():
    """lsblk supplies hardware identity only. Mounts come from KodiELEC."""
    result = subprocess.run(
        ["/usr/bin/lsblk", "--json", "--paths", "--output", "PATH,TYPE,TRAN,UUID,PARTUUID"],
        check=True, capture_output=True, timeout=5,
    )
    return json.loads(result.stdout)["blockdevices"]


def observed_mounts(path=Path("/proc/self/mountinfo")):
    def unescape(value):
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)

    result = []
    for line in path.read_text().splitlines():
        details, separator, backend = line.partition(" - ")
        if not separator:
            raise ValueError("Invalid kernel mount table")
        _, _, _, _, target, options, *_ = details.split()
        kind, device, super_options = backend.split(maxsplit=2)
        result.append(Mount(unescape(device), Path(unescape(target)), kind,
                            "ro" in options.split(",") or "ro" in super_options.split(",")))
    return result


def sources_from_settings(settings, *, mounts=None, devices=None):
    """Kodi 21 adapter. It reads existing mounts only and queries block devices if USB is enabled."""
    mounts = observed_mounts() if mounts is None else mounts
    result = []
    if settings.getSettingBool("r13_local_enabled"):
        path = settings.getSettingString("r13_local_root") or str(LOCAL_DEFAULT)
        try:
            result.append(local_source(path, mounts=mounts))
        except (FileNotFoundError, ValueError):
            pass
    if settings.getSettingBool("r13_usb_enabled"):
        manual = settings.getSettingString("r13_usb_uuids")
        selectors = tuple({"uuid": uuid.strip()} for uuid in manual.split(",") if uuid.strip())
        result.extend(resolve_usb(observed_block_devices() if devices is None else devices, mounts,
                                  enabled=True, selectors=selectors,
                                  folder=settings.getSettingString("r13_usb_rom_root") or "roms"))
    if settings.getSettingBool("r13_usb_first"):
        result.sort(key=lambda source: source.identity == "local")
    return tuple(result)


def persist_location(index, *, stable_id, identity_proved, source, relative):
    """Update an unambiguous resource location while retaining its personal key."""
    name = Path(relative)
    if (identity_proved is not True or not IDENTITY.fullmatch(stable_id) or not relative
            or name.is_absolute() or ".." in name.parts):
        raise ValueError("Unproven game identity")
    row = {"source": source.identity, "relative": name.as_posix()}
    with index.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        current = json.loads(index.read_bytes()) if index.exists() else {}
        if current.get(stable_id) != row:
            current[stable_id] = row
            durable_replace(index, json.dumps(current, sort_keys=True).encode())
