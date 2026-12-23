# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve existing local and USB sources without mounting or scanning the provider."""
from collections import Counter
from dataclasses import dataclass
import fcntl
import json
from pathlib import Path
from typing import Optional
import re
import stat
import subprocess

from editorial import durable_replace

LOCAL_DEFAULT = Path("/storage/roms")
COMMON_ROMS = Path("emulators/roms")
USB_PROTECTION = Path("/run/credentials/masqelec-retro-frontend.service/usb-system-disks")
SOURCE_PREFERENCES = USB_PROTECTION.with_name("source-preferences")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
SUPPORTED = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "vfat", "exfat", "ntfs", "ntfs3", "fuseblk"}
IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
USB_ALIASES = {"megadrive": ("genesis",), "psx": ("ps1", "playstation"),
               "mastersystem": ("sms",), "gamegear": ("gg",),
               "gba": ("gameboyadvance",), "gb": ("gameboy",), "gbc": ("gameboycolor",),
               "nes": ("famicom",), "snes": ("sfc", "superfamicom"),
               "mame": ("mame2003-plus", "mame2003_plus"),
               "sega32x": ("32x",), "nds": ("nintendods",), "n64": ("nintendo64",),
               "segacd": ("megacd",), "dreamcast": ("dc",),
               "pcengine": ("pce", "turbografx16", "tg16"), "psp": ("playstationportable",)}


@dataclass(frozen=True)
class Mount:
    device: str
    root: Path
    fs: str
    readonly: bool
    block_number: str = ""
    mount_id: int = 0


@dataclass(frozen=True)
class Source:
    identity: str
    roms: Path
    readonly: bool
    library: Optional[Path] = None
    volume: Optional[Path] = None
    mount_id: int = 0

    def system_directory(self, system):
        if system == "ports" and self.library is not None:
            return self.library / "ports"
        canonical = self.roms / system
        if not self.identity.startswith("usb-") or canonical.exists() or canonical.is_symlink():
            return canonical
        candidates = []
        for alias in USB_ALIASES.get(system, ()):
            path = self.roms / alias
            try:
                info = path.lstat()
                if stat.S_ISDIR(info.st_mode) and info.st_dev == self.roms.lstat().st_dev:
                    candidates.append(path)
            except OSError:
                continue
        return candidates[0] if len(candidates) == 1 else canonical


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


def resolve_usb(devices, mounts, *, enabled, selectors=(), folder="roms", common_layout=False):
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
    identities = {dev: item.get("uuid") for dev, item in matches.items()}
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
        if not found or duplicates[found] != 1 or not IDENTITY.fullmatch(found):
            continue
        if identity is None:
            identity = found
        elif not IDENTITY.fullmatch(identity):
            raise ValueError("Invalid configured source identity")
        candidates = volume_mounts(device, matches[device].get("block_number"), mounts)
        candidates = [m for m in candidates if m.fs in SUPPORTED]
        if len(candidates) != 1:
            continue
        mount, = candidates
        if not common_layout:
            layouts = ((subdir, False),)
        elif subdir in {COMMON_ROMS, Path("roms")}:
            layouts = ((COMMON_ROMS, True), (Path("roms"), False))
        else:
            layouts = ((subdir, False), (COMMON_ROMS, True))
        for directory, common in layouts:
            try:
                root = absolute_local(mount.root / directory)
            except (ValueError, FileNotFoundError):
                continue
            library = root.parent if common else None
            boundary = library if common else root
            if any(other.root != mount.root and
                   (boundary.is_relative_to(other.root) or
                    common and other.root.is_relative_to(boundary))
                   and other.root.is_relative_to(mount.root) for other in mounts):
                continue
            break
        else:
            continue
        if identity in sources and sources[identity].roms != root:
            raise ValueError("Ambiguous configured USB identity")
        sources[identity] = Source("usb-" + identity, root, mount.readonly, library, mount.root, mount.mount_id)
    return tuple(sources.values())


def read_attribute(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


# Adapted from KodiELEC Settings storage.py, blob 67894c9bda9a0a4f5f5c2a94075f973b90dd19e7.
def usb_disks(block):
    for link in sorted(block.iterdir()):
        disk = link.resolve()
        if not any((parent / "subsystem").resolve().name == "usb" for parent in disk.parents):
            continue
        if not read_attribute(disk / "dev") or not (disk / "size").is_file():
            continue
        try:
            partitions = sorted(path for path in disk.iterdir() if (path / "partition").is_file())
        except FileNotFoundError:
            continue
        yield disk, partitions


def volume_mounts(device, number, mounts):
    return [mount for mount in mounts if (number and mount.block_number == number)
            or (mount.device == device and (not number or not mount.block_number
                                           or mount.fs == "fuseblk"))]


def system_disks_known(mounts, sys_devices, *, essential=(Path("/flash"), Path("/storage"))):
    disks = set()
    for path in essential:
        # A sandbox can stack an inaccessible tmpfs over /flash. Use the block backing.
        backings = {sys_devices / mount.block_number for mount in mounts
                    if mount.root == path and re.fullmatch(r"[0-9]+:[0-9]+", mount.block_number)
                    and (sys_devices / mount.block_number).is_symlink()}
        if len(backings) != 1:
            return None
        try:
            backing = backings.pop().resolve(strict=True)
            physical = backing.parent if (backing / "partition").is_file() else backing
            if not read_attribute(physical / "dev") or any((physical / "slaves").iterdir()):
                return None
        except OSError:
            return None
        disks.add(physical)
    return disks


def usb_protection_snapshot(mounts):
    """Capture the protected system disks while both firmware mounts are visible."""
    disks = system_disks_known(mounts, Path("/sys/dev/block"))
    if not disks:
        raise ValueError("No se pudieron identificar los discos del sistema")
    return {
        "boot_id": BOOT_ID.read_text().strip(),
        "disks": [{"device": read_attribute(disk / "dev"), "inode": disk.stat().st_ino}
                  for disk in sorted(disks)],
    }


def protected_usb_disks(snapshot, mounts, sys_devices):
    if (not isinstance(snapshot, dict) or set(snapshot) != {"boot_id", "disks"}
            or snapshot["boot_id"] != BOOT_ID.read_text().strip()
            or not isinstance(snapshot["disks"], list) or not 1 <= len(snapshot["disks"]) <= 2):
        raise ValueError("Protección USB inválida o de otro arranque")
    protected = set()
    for row in snapshot["disks"]:
        if (not isinstance(row, dict) or set(row) != {"device", "inode"}
                or not isinstance(row["device"], str) or not re.fullmatch(r"[0-9]+:[0-9]+", row["device"])
                or type(row["inode"]) is not int):
            raise ValueError("Identidad de disco del sistema inválida")
        disk = (sys_devices / row["device"]).resolve(strict=True)
        if (read_attribute(disk / "dev") != row["device"] or disk.stat().st_ino != row["inode"]
                or (disk / "partition").is_file() or any((disk / "slaves").iterdir())):
            raise ValueError("Cambió la identidad de un disco del sistema")
        protected.add(disk)
    storage = system_disks_known(mounts, sys_devices, essential=(Path("/storage"),))
    if len(protected) != len(snapshot["disks"]) or not storage or not storage <= protected:
        raise ValueError("La protección USB no corresponde al montaje de almacenamiento")
    return protected


def partition_identity(disk, volume):
    """Transient hotplug check, adapted from Settings. Never used as a source ID."""
    try:
        generation = read_attribute(disk / "diskseq") or next(
            (serial for parent in disk.parents if (serial := read_attribute(parent / "serial"))), "")
        return (read_attribute(volume / "dev"), read_attribute(volume / "start"),
                read_attribute(volume / "size"), generation,
                disk.stat().st_ino, volume.stat().st_ino)
    except FileNotFoundError:
        return None


def filesystem_uuid(device, number, udev, uuid_links):
    metadata = read_attribute(udev / f"b{number}")
    for line in metadata.splitlines():
        if line.startswith("E:ID_FS_UUID="):
            uuid = line.partition("=")[2]
            if IDENTITY.fullmatch(uuid):
                return uuid
    try:
        aliases = {link.name for link in uuid_links.iterdir()
                   if IDENTITY.fullmatch(link.name) and link.is_symlink() and link.resolve() == device}
        if len(aliases) > 1:
            return None
        if aliases:
            return aliases.pop()
    except (OSError, RuntimeError):
        pass
    try:
        if not stat.S_ISBLK(device.stat().st_mode):
            return None
        result = subprocess.run(["/usr/sbin/blkid", "-c", "/dev/null", str(device)], check=True,
                                capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r'(?:^|\s)UUID="([^"]+)"', result.stdout)
    return match[1] if match and IDENTITY.fullmatch(match[1]) else None


def observed_block_devices(*, mounts=None, protection=None, block=Path("/sys/block"),
                           sys_devices=Path("/sys/dev/block"), udev=Path("/run/udev/data"),
                           uuid_links=Path("/dev/disk/by-uuid")):
    """Observe mounted USB volumes without invoking a mount manager."""
    mounts = observed_mounts() if mounts is None else mounts
    system = (system_disks_known(mounts, sys_devices) if protection is None
              else protected_usb_disks(protection, mounts, sys_devices))
    if system is None:
        return ()
    devices = []
    for disk, partitions in usb_disks(block):
        if disk in system:
            continue
        for volume in partitions or [disk]:
            identity = partition_identity(disk, volume)
            device = Path("/dev") / volume.name
            if identity is None or not re.fullmatch(r"[0-9]+:[0-9]+", identity[0]):
                continue
            number = identity[0]
            if not any(mount.fs in SUPPORTED for mount in volume_mounts(str(device), number, mounts)):
                continue
            uuid = filesystem_uuid(device, number, udev, uuid_links)
            if partition_identity(disk, volume) == identity:
                devices.append({"type": "part" if partitions else "disk", "tran": "usb",
                                "path": str(device), "uuid": uuid, "block_number": number})
    return devices


def observed_mounts(path=Path("/proc/self/mountinfo")):
    def unescape(value):
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)

    result = []
    for line in path.read_text().splitlines():
        details, separator, backend = line.partition(" - ")
        if not separator:
            raise ValueError("Invalid kernel mount table")
        mount_id, _, number, _, target, options, *_ = details.split()
        kind, device, super_options = backend.split(maxsplit=2)
        result.append(Mount(unescape(device), Path(unescape(target)), kind,
                            "ro" in options.split(",") or "ro" in super_options.split(","), number, int(mount_id)))
    return result


def validate_source_preferences(values):
    required = {"local_root", "usb_uuids", "usb_rom_root"}
    if (not isinstance(values, dict) or not required <= values.keys()
            or values.keys() - required - {"common_layout"}
            or type(values.get("common_layout", False)) is not bool):
        raise ValueError("Invalid source preferences")
    for key in ("local_root", "usb_rom_root"):
        text = values[key]
        if (not isinstance(text, str) or not text or len(text) > 1024
                or any(ord(char) < 32 for char in text) or ".." in Path(text).parts
                or Path(text).is_absolute() != (key == "local_root")):
            raise ValueError("Invalid ROM directory")
    uuids = values["usb_uuids"]
    if (not isinstance(uuids, list) or len(uuids) > 32
            or any(not isinstance(uuid, str) or not IDENTITY.fullmatch(uuid) for uuid in uuids)):
        raise ValueError("Invalid USB UUID selection")
    return values


def source_preferences(settings):
    return validate_source_preferences({
        "local_root": settings.getSettingString("r13_local_root") or str(LOCAL_DEFAULT),
        "usb_uuids": list(dict.fromkeys(
            uuid.strip() for uuid in settings.getSettingString("r13_usb_uuids").split(",") if uuid.strip()
        )),
        "usb_rom_root": settings.getSettingString("r13_usb_rom_root") or "roms",
    })


def sources_from_settings(settings, *, mounts=None, devices=None):
    """Kodi 21 adapter. It reads existing mounts only and queries block devices if USB is enabled."""
    mounts = observed_mounts() if mounts is None else mounts
    result = []
    # LOCAL is retained for technical storage and historical IPC only.
    if settings.getSettingBool("r13_usb_enabled"):
        manual = settings.getSettingString("r13_usb_uuids")
        selectors = tuple({"uuid": uuid.strip()} for uuid in manual.split(",") if uuid.strip())
        result.extend(resolve_usb(observed_block_devices(mounts=mounts) if devices is None else devices, mounts,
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
