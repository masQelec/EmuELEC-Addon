"""One local, explicitly admitted native port, independent of the Cloud provider.

The existing game unit, selection framing, graphics barriers and recovery
remain responsible for the lifecycle. Neither ES nor local content supplies
a command, executable path, environment or systemd property.
"""
from contextlib import contextmanager, ExitStack
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import stat
import subprocess
from threading import Event
import time
from zipfile import BadZipFile
from xml.etree import ElementTree as XML

from editorial import durable_replace

from gaming_session import Session, UNIT, bind_property, exited, stop_game, game_running
from gaming_v1 import ProtocolError
from library import Entry
from native_registry import GALAXY_ID, GAMES, CLOUD_PROFILES, elf_abi, cloud_engine_release
from native_runtime import ALIASES, LAUNCHER, LIB, RECEIPT, ENGINE, bundle, reuse_bundle, parse_manifest
from path_trust import TrustedTree, descriptor_mount, read_mounts, check_node
from storage import IDENTITY
from profiles import directory
from usb_persistence import Personal, art_header, volume_path

LOCAL_PORT = Path("/storage/roms/ports/smg")
CREDENTIAL = Path("/run/credentials/masqelec-retro-frontend.service/native-selection")
DATA = Path("/var/lib/masqelec_retro/native-ports") / GALAXY_ID
SELECT_PREFIX = "/run/masqelec-native-select-"
VARIANTS = dict(CLOUD_PROFILES[GALAXY_ID].markers)
MEMBERS = ("galaxy.aarch64", "gamedata", "embedded")
STATE_ROOTS = frozenset({"saves", "shadercache"})
FRONTEND = "masqelec-retro-frontend.service"
FRONTEND_GROUP = "/system.slice/" + FRONTEND
BINARY_LIMIT = 32 * 1024 * 1024
RUN_ROOT = Path("/run")

# Fixed, port-private HDMI candidate for the physically observed NG PCM.
# The kernel card and playback endpoint are checked before using it. No
# ALSA hooks, global configuration or mixer state are changed.
GALAXY_ALSA_PROFILE = """defaults.namehint.showall off
defaults.namehint.basic on
defaults.namehint.extended off
pcm.!default {
    type plug
    rate_converter "linear"
    slave {
        pcm {
            type hw
            card "AMLAUGESOUND"
            device 1
        }
        rate 48000
        format S24_LE
        channels 2
    }
    hint {
        show on
        description "EmuELEC Galaxy HDMI"
    }
}
ctl.!default {
    type hw
    card "AMLAUGESOUND"
}
"""
OPTIONS_LIMIT = 64 * 1024
EDITORIAL_LIMIT = 64 * 1024
ARTWORK_LIMIT = 2 * 1024 * 1024
EDITORIAL_FIELDS = ("desc", "releasedate", "developer", "publisher", "genre",
                    "players", "region", "lang")
# Translate the exact supplied metadata, never replace an edited description.
GALAXY_DESCRIPTION = (
    "Mario heads into space to rescue Princess Peach, running across tiny planets "
    "and gravity-bending galaxies to collect Power Stars. A native port built on "
    "the Petari decompilation; it needs your own copy of the game."
)
GALAXY_DESCRIPTION_ES = (
    "Mario viaja al espacio para rescatar a la princesa Peach. Recorre pequeños "
    "planetas y galaxias donde cambia la gravedad para reunir las Superestrellas. "
    "Port nativo basado en la decompilación Petari; requiere tu propia copia del juego."
)


def entry(variant, source=None):
    if variant not in VARIANTS.values():
        raise ValueError("Invalid Galaxy variant")
    if source is not None and (not isinstance(source, str) or not source.startswith("usb-")
                               or not IDENTITY.fullmatch(source)):
        raise ValueError("Invalid native USB identity")
    prefix = "native-local:" if source is None else "native-usb:" + source + ":"
    return Entry(prefix + GALAXY_ID + ":" + variant, "ports",
                 GAMES[GALAXY_ID].title, "native-local",
                 Path("/run/masqelec-native-entry") / (GALAXY_ID + ".native"),
                 "NATIVE_LOCAL" if source is None else "NATIVE_USB", True)


def editorial_file(parent, name, limit):
    """Read only fixed optional port metadata/artwork on the admitted mount."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or not 0 < info.st_size <= limit
                    or descriptor_mount(fd) != descriptor_mount(parent)):
                return None
            raw = stream.read(limit + 1)
            final = os.fstat(fd)
            if (len(raw) != info.st_size or final.st_size != info.st_size
                    or final.st_mtime_ns != info.st_mtime_ns
                    or final.st_ctime_ns != info.st_ctime_ns):
                return None
            return raw
    except (OSError, ValueError):
        return None


def editorial_fields(game_id, raw):
    if not raw:
        return {}
    try:
        text = raw.decode("utf-8-sig")
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
            return {}
        root = XML.fromstring(text)
        if root.tag != "gameList":
            return {}
        rows = [row for row in root.findall("game")
                if row.findtext("name", "").strip() == GAMES[game_id].title]
        if len(rows) != 1:
            return {}
        row = rows[0]
    except (UnicodeError, XML.ParseError, ValueError):
        return {}
    fields = {}
    for field in EDITORIAL_FIELDS:
        value = row.findtext(field, "").strip()
        if not value:
            continue
        if field == "releasedate" and not re.fullmatch(r"[0-9]{8}T[0-9]{6}", value):
            continue
        fields[field] = value[:16384 if field == "desc" else 256]
    if game_id == GALAXY_ID and fields.get("desc") == GALAXY_DESCRIPTION:
        fields["desc"] = GALAXY_DESCRIPTION_ES
    if fields.get("genre", "").casefold() == "platformer":
        fields["genre"] = "Plataformas"
    return fields


def port_editorial(game_id, parent, runtime_dir, token):
    """Only copy bounded presentation assets into the private frontend lane."""
    fields = editorial_fields(game_id, editorial_file(parent, "gameinfo.xml", EDITORIAL_LIMIT))
    try:
        artwork = runtime_dir / "native-editorial"
        artwork.mkdir(mode=0o700, exist_ok=True)
        directory(artwork, runtime_dir)
    except (OSError, ValueError):
        return fields
    for name, field in (("cover", "image"), ("screenshot", "thumbnail")):
        for extension in (".jpg", ".jpeg", ".png", ".webp"):
            raw = editorial_file(parent, name + extension, ARTWORK_LIMIT)
            if not raw or not art_header(raw[:16], extension):
                continue
            target = artwork / (token + "-" + name + extension)
            try:
                durable_replace(target, raw)
            except OSError:
                continue
            fields[field] = str(target)
            break
    if "image" not in fields and "thumbnail" in fields:
        fields["image"] = fields["thumbnail"]
    return fields


def selection_editorial(item, source_id, available, runtime_dir, *, game_id=GALAXY_ID):
    """Locate metadata solely through the original admitted source/registry."""
    try:
        if source_id is None:
            port = LOCAL_PORT.parent / GAMES[game_id].folder
            pinned = os.open(port, os.O_PATH | os.O_NOFOLLOW | os.O_DIRECTORY)
            try:
                mount = descriptor_mount(pinned)
            finally:
                os.close(pinned)
            boundary, parts = port, ()
        else:
            matches = [source for source in available if source.identity == source_id
                       and source.volume is not None and source.mount_id]
            if len(matches) != 1:
                return item
            source = matches[0]
            boundary, mount = source.volume, source.mount_id
            parts = (source.roms / "ports" / GAMES[game_id].folder).relative_to(boundary).parts
        with volume_path(boundary, mount, parts, reading=True) as parent:
            fields = port_editorial(game_id, parent, runtime_dir,
                                    hashlib.sha256(item.key.encode()).hexdigest())
        if fields:
            print("R22 NATIVE_EDITORIAL=" + ",".join(sorted(fields)), flush=True)
            return replace(item, metadata=tuple(fields.items()))
    except (OSError, ValueError, RuntimeError):
        # The optional metadata is not an admission gate for a verified game.
        pass
    return item


def selection(path=CREDENTIAL, *, available=(), runtime_dir=None, stable=False):
    # The systemd credential is private to the admitted frontend. No path
    # received in it is used for file access except this fixed socket name.
    with path.open("rb") as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise ValueError("Oversized native credential")
    value = json.loads(raw)
    if (not isinstance(value, dict) or set(value) not in ({"socket", "secret", "variant"}, {"socket", "secret", "variant", "source"})
            or not isinstance(value["socket"], str)
            or not re.fullmatch(SELECT_PREFIX + "[0-9a-f]{16}", value["socket"])
            or not isinstance(value["secret"], str) or not re.fullmatch("[0-9a-f]{64}", value["secret"])):
        raise ValueError("Invalid native credential")
    if "source" in value and value["source"] is None:
        raise ValueError("Invalid native USB credential")
    item = entry(value["variant"], value.get("source"))
    if stable and "source" in value:
        # A stale credential can never keep a disconnected USB candidate visible.
        # The supervisor still owns final content and mount verification at launch.
        matches = [source for source in available if source.identity == value["source"]
                   and source.volume is not None and not source.readonly and source.mount_id]
        if len(matches) != 1:
            return None
    if runtime_dir is not None:
        item = selection_editorial(item, value.get("source"), available, runtime_dir)
    from native_library import local_entry
    return local_entry(item, GALAXY_ID, value["variant"], value.get("source")) if stable else item


def content_tree(path, *, packaged=False):
    path = Path(path)
    required = ("gamedata/.prepared",) if packaged else ("galaxy.aarch64", "gamedata/.prepared")
    tree = TrustedTree(path, required,
                       scan=("gamedata", "embedded"), squashfs_content=packaged)
    with tree.open() as (fd, expected):
        if any(path / name not in expected or not stat.S_ISDIR(expected[path / name][2])
               for name in ("gamedata", "embedded")):
            raise ValueError("Missing prepared native subtree")
        for member, snapshot in expected.items():
            if member.is_relative_to(path):
                mode = snapshot[2]
                if stat.S_ISDIR(mode) and mode & 0o005 != 0o005:
                    raise PermissionError("Prepared native directory is not readable by the game")
                if stat.S_ISREG(mode) and not mode & 0o004:
                    raise PermissionError("Prepared native file is not readable by the game")
        data_fd = os.open("gamedata", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        try:
            marker_fd = os.open(".prepared", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=data_fd)
            with os.fdopen(marker_fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                snap = expected[path / "gamedata/.prepared"]
                if (descriptor_mount(stream.fileno()) != snap[0].mount_id or info.st_ino != snap[1]
                        or not stat.S_ISREG(info.st_mode)):
                    raise PermissionError("Prepared Galaxy marker changed")
                marker = stream.read(65)
        finally:
            os.close(data_fd)
        variant = VARIANTS.get(marker.decode("ascii").strip()) if len(marker) <= 64 else None
        if not variant:
            raise ValueError("Unaccredited Galaxy data revision")
        if not packaged:
            binary_fd = os.open("galaxy.aarch64", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(binary_fd, "rb") as stream:
                verify_executable(stream)
        if tree.immutable_content(expected):
            tree.verify_content_root(expected)
        else:
            tree.verify(expected)
    return tree, expected, variant


class USBTree:
    """Admitted ext4 USB, not a general exception to package-path trust."""
    def __init__(self, source, *, packaged=False):
        self.packaged = packaged
        if (source.volume is None or not source.mount_id or source.readonly
                or not source.identity.startswith("usb-") or not IDENTITY.fullmatch(source.identity)):
            raise ValueError("Native USB must be an admitted writable device")
        self.source = source
        self.root = source.roms / "ports/smg"
        self.parts = self.root.relative_to(source.volume).parts
        self.mount = self.live_mount()

    def live_mount(self):
        source = self.source
        mounts = read_mounts()
        matching = [m for m in mounts if m.target == source.volume]
        if (len(matching) != 1 or matching[0].mount_id != source.mount_id
                or matching[0].fs != "ext4" or matching[0].root != "/"
                or matching[0].readonly or matching[0].super_readonly):
            raise PermissionError("Native USB mount no longer accredited")
        # No nested mount inside the port, including one hidden by a bind.
        if any(m.target.is_relative_to(self.root) for m in mounts):
            raise PermissionError("Nested mount in native USB content")
        return matching[0]

    def check_live(self):
        if self.live_mount() != self.mount:
            raise PermissionError("Native USB changed during session")
        with volume_path(self.source.volume, self.mount.mount_id, self.parts, reading=True) as fd:
            info = os.fstat(fd)
            check_node(self.root, info, self.mount, directory=True)
            identity = (info.st_ino, info.st_dev, info.st_mode, info.st_uid, info.st_gid)
            if hasattr(self, "identity") and identity != self.identity:
                raise PermissionError("Native USB directory identity changed")
            self.identity = identity

    @contextmanager
    def open(self):
        self.check_live()
        expected = {}
        def record(fd, path, directory):
            info = os.fstat(fd)
            if (descriptor_mount(fd) != self.mount.mount_id
                    or f"{os.major(info.st_dev)}:{os.minor(info.st_dev)}" != self.mount.device):
                raise PermissionError("Native USB crossed mount")
            check_node(path, info, self.mount, directory=directory)
            if (directory and info.st_mode & 0o005 != 0o005
                    or not directory and (not info.st_mode & 0o004 or info.st_nlink != 1)):
                raise PermissionError("Native USB content not safely readable")
            if len(expected) >= 10000 or len(path.relative_to(self.root).parts) > 32:
                raise ValueError("Native USB tree exceeds pilot traversal bounds")
            expected[path] = (self.mount, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
                              (info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        def walk(parent, path, name, directory=None):
            fd = os.open(name, os.O_PATH | os.O_NOFOLLOW
                         | (os.O_DIRECTORY if directory else 0), dir_fd=parent)
            try:
                info = os.fstat(fd)
                is_dir = stat.S_ISDIR(info.st_mode)
                if directory is not None and directory != is_dir:
                    raise PermissionError("Unexpected USB member type")
                record(fd, path, is_dir)
                if is_dir:
                    readable = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
                    try:
                        for member in sorted(os.listdir(readable)):
                            walk(readable, path / member, member)
                    finally:
                        os.close(readable)
            finally:
                os.close(fd)
        with volume_path(self.source.volume, self.mount.mount_id, self.parts, reading=True) as fd:
            record(fd, self.root, True)
            for name in (MEMBERS[1:] if self.packaged else MEMBERS):
                walk(fd, self.root / name, name, name != "galaxy.aarch64")
            yield fd, expected
        self.check_live()

    def verify(self, expected=None):
        with self.open() as (_, current):
            if expected is not None and current != expected:
                raise PermissionError("Native USB content changed")
            return current


def usb_content(source, *, packaged=False):
    tree = USBTree(source, packaged=packaged)
    with tree.open() as (fd, expected):
        if tree.root / "gamedata/.prepared" not in expected:
            raise ValueError("Missing prepared native marker")
        data = os.open("gamedata", os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=fd)
        try:
            with os.fdopen(os.open(".prepared", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                   dir_fd=data), "rb") as stream:
                marker = stream.read(65)
            variant = VARIANTS.get(marker.decode("ascii").strip()) if len(marker) <= 64 else None
        finally:
            os.close(data)
        if variant is None:
            raise ValueError("Unaccredited Galaxy data revision")
        if not packaged:
            with os.fdopen(os.open("galaxy.aarch64", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                   dir_fd=fd), "rb") as stream:
                verify_executable(stream)
    tree.verify(expected)
    return tree, expected, variant


def verify_executable(stream, output=None, *, expected_sha=None):
    if expected_sha is None:
        expected_sha = GAMES[GALAXY_ID].variants["aarch64"].sha256
    info = os.fstat(stream.fileno())
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= BINARY_LIMIT
            or elf_abi(stream.read(64)) != "aarch64"):
        raise ValueError("Wrong Galaxy executable")
    stream.seek(0)
    digest = hashlib.sha256()
    remaining = info.st_size
    while remaining:
        block = stream.read(min(remaining, 256 * 1024))
        if not block:
            raise ValueError("Galaxy executable truncated")
        digest.update(block)
        if output is not None:
            output.write(block)
        remaining -= len(block)
    after = os.fstat(stream.fileno())
    if (stream.read(1) or digest.hexdigest() != expected_sha
            or (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
            != (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)):
        raise ValueError("Unaccredited Galaxy executable")


def stage_executable(parent, target):
    # USB remains noexec; only the fixed, verified ELF is copied, into tmpfs.
    with os.fdopen(os.open("galaxy.aarch64", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                           dir_fd=parent), "rb") as source:
        with target.open("xb") as output:
            verify_executable(source, output)
            output.flush()
            os.fchmod(output.fileno(), 0o555)


def stage_packaged_engine(runtime, snapshot, target):
    """Read only the package-selected executable; never use content as a fallback."""
    with runtime.open() as (fd, current):
        if current != snapshot or runtime.root / ENGINE not in current:
            raise PermissionError("Packaged engine changed")
        with os.fdopen(os.open("SHA256SUMS", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                               dir_fd=fd), "rb") as stream:
            digest = parse_manifest(stream.read(262145))[ENGINE]
        with os.fdopen(os.open(ENGINE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                               dir_fd=fd), "rb") as source:
            info = os.fstat(source.fileno())
            snap = current[runtime.root / ENGINE]
            if (descriptor_mount(source.fileno()) != snap[0].mount_id or info.st_ino != snap[1]
                    or info.st_mode != snap[2] or info.st_uid != snap[3] or info.st_gid != snap[4]
                    or (info.st_size, info.st_mtime_ns, info.st_ctime_ns) != snap[5]):
                raise PermissionError("Packaged engine inode changed")
            with target.open("xb") as output:
                verify_executable(source, output, expected_sha=digest)
                output.flush()
                os.fchmod(output.fileno(), 0o555)
        runtime.verify(snapshot)


def ram_lane(lane):
    fd = os.open(lane, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        mount = next((m for m in read_mounts() if m.mount_id == descriptor_mount(fd)), None)
        flags = os.fstatvfs(fd).f_flag
        if not mount or mount.fs != "tmpfs" or flags & (os.ST_NOEXEC | os.ST_RDONLY):
            raise PermissionError("Native USB requires writable executable RAM, not flash")
    finally:
        os.close(fd)


def frontend_identity(platform):
    status, pid = platform.unit_status(FRONTEND)
    if status != "active" or not pid.isdecimal() or int(pid) <= 1:
        raise PermissionError("Native frontend identity unavailable")
    if int(pid) not in platform.cgroup_pids(FRONTEND_GROUP):
        raise PermissionError("Unaccredited native frontend PID")
    fields = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines()
                  if ":" in line)
    uid, gid = (tuple(map(int, fields[key].split())) for key in ("Uid", "Gid"))
    if not uid[0] or not gid[0] or len(set(uid)) != 1 or len(set(gid)) != 1:
        raise PermissionError("Native frontend not unprivileged")
    return uid[0], gid[0]


def galaxy_audio_profile(lane, asound=Path("/proc/asound")):
    """Stage an immutable config only for the measured Amlogic HDMI endpoint."""
    try:
        card = (asound / "card0/id").read_text(encoding="ascii").strip()
        pcm = (asound / "pcm").read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeError):
        card, pcm = "", []
    matched = card == "AMLAUGESOUND" and any(
        line.startswith("00-01:") and "TDM-B-T9015" in line
        and re.search(r"\bplayback [1-9][0-9]*\b", line) for line in pcm
    )
    if not matched:
        print("R22 GALAXY_AUDIO_PROFILE=FIRMWARE_DEFAULT (unmatched PCM)", flush=True)
        return False
    path = lane / "galaxy-alsa.conf"
    with path.open("x", encoding="ascii") as stream:
        stream.write(GALAXY_ALSA_PROFILE)
    path.chmod(0o444)
    print("R22 GALAXY_AUDIO_PROFILE=HDMI_48K_S24_STEREO", flush=True)
    return True


def seed_galaxy_language(saves):
    """Native system settings, distinct from the hand-edited port options."""
    path = saves / "settings.txt"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+b") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise PermissionError("Unsafe Galaxy settings")
        raw = stream.read(OPTIONS_LIMIT + 1)
        if len(raw) > OPTIONS_LIMIT:
            print("R22 GALAXY_LANGUAGE=preserved (oversized settings)", flush=True)
            return
        if any(line.startswith(b"language=") for line in raw.splitlines()):
            print("R22 GALAXY_LANGUAGE=existing (settings.txt)", flush=True)
        else:
            stream.seek(0, os.SEEK_END)
            stream.write((b"\n" if raw and not raw.endswith(b"\n") else b"") + b"language=1\n")
            print("R22 GALAXY_LANGUAGE=seeded Spanish (1) settings.txt", flush=True)

    # Earlier candidates appended this exact, unsupported line to options.txt.
    # Remove only that line, in the private restored RAM state. Do not create
    # options.txt: the engine provides its own default controls/display template.
    try:
        fd = os.open(saves / "options.txt", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return
    with os.fdopen(fd, "r+b") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise PermissionError("Unsafe Galaxy options")
        raw = stream.read(OPTIONS_LIMIT + 1)
        if len(raw) > OPTIONS_LIMIT:
            return
        lines = raw.splitlines(keepends=True)
        legacy = [i for i, line in enumerate(lines) if line.rstrip(b"\r\n") == b"language=1"]
        if len(legacy) == 1:
            del lines[legacy[0]]
            stream.seek(0)
            stream.write(b"".join(lines))
            stream.truncate()
            print("R22 GALAXY_LEGACY_OPTIONS_LANGUAGE=removed", flush=True)


def prepare_usb_state(lane, personal, identity):
    state = lane / "state"
    state.mkdir(mode=0o700)
    try:
        personal.load(state, roots=STATE_ROOTS)
    except BadZipFile as error:
        raise ValueError("Invalid native USB state archive") from error
    for name in STATE_ROOTS:
        (state / name).mkdir(mode=0o700, exist_ok=True)
        (lane / name).symlink_to(state / name)
    seed_galaxy_language(state / "saves")
    # Only freshly extracted archive files in our own empty RAM lane are
    # chowned, never paths supplied by the USB or the running engine.
    for parent, directories, files in os.walk(state, topdown=False):
        for name in files + directories:
            path = Path(parent) / name
            info = path.lstat()
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                raise PermissionError("Unsafe native personal member")
            os.chmod(path, 0o700 if stat.S_ISDIR(info.st_mode) else 0o600)
            os.chown(path, *identity, follow_symlinks=False)
        os.chmod(parent, 0o700)
        os.chown(parent, *identity, follow_symlinks=False)
    return state


def backup_pending_state(lane, variant):
    """Preserve interrupted USB state separately, never replace active saves.

    Called only after unit retirement and mount verification. If persistence
    fails, the original private RAM lane remains for manual recovery.
    """
    from profile_storage import PROFILE_PARENT, private_parent, fsync_directory
    from usb_persistence import create_archive
    if variant not in VARIANTS.values():
        raise ValueError("Invalid native recovery variant")
    owner = (lane / "unsaved-state").read_text().strip()
    if not owner.startswith("usb-") or not IDENTITY.fullmatch(owner):
        raise ValueError("Invalid native recovery owner")
    private_parent()
    recovery = PROFILE_PARENT / "native-recovery"
    with TrustedTree(PROFILE_PARENT, ()).open():
        recovery.mkdir(mode=0o700, exist_ok=True)
    with TrustedTree(recovery, ()).open():
        if stat.S_IMODE(recovery.lstat().st_mode) != 0o700:
            raise PermissionError("Native recovery directory must be private")
        # Lane name is supervisor-generated; archive is deliberately distinct
        # from every active internal or USB personal workspace.
        target = recovery / (owner + "-" + variant + "-" + lane.name + ".zip")
        if os.path.lexists(target):
            raise FileExistsError(target)
        partial = target.with_suffix(".partial")
        with partial.open("xb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            create_archive(stream, lane / "state", roots=STATE_ROOTS)
            stream.flush()
            os.fsync(stream.fileno())
        # Atomic publication without replacing a previous recovery archive.
        os.link(partial, target, follow_symlinks=False)
        partial.unlink()
        fsync_directory(recovery)
        fsync_directory(PROFILE_PARENT)
    return target


@contextmanager
def projection(tree, expected, variant, verify_retired, *, usb_state=None, packaged_engine=None):
    """Pin two data trees; USB ELF is verified in RAM, LOCAL retains three RO binds."""
    lane = RUN_ROOT / ("masqelec-native-" + secrets.token_hex(8))
    lane.mkdir(mode=0o755)
    lane.chmod(0o755)
    try:
        if usb_state is not None or packaged_engine is not None:
            ram_lane(lane)
        galaxy_audio_profile(lane)
        if usb_state is not None:
            personal, identity = usb_state
            prepare_usb_state(lane, personal, identity)
        elif packaged_engine is None:
            (lane / "galaxy.aarch64").touch(mode=0o644, exist_ok=False)
        for directory in ("gamedata", "embedded"):
            (lane / directory).mkdir(mode=0o755)
            (lane / directory).chmod(0o755)
        if usb_state is None:
            for directory in STATE_ROOTS:
                (lane / directory).symlink_to(DATA / variant / directory)
        with ExitStack() as stack:
            fd, current = stack.enter_context(tree.open())
            if current != expected:
                raise PermissionError("Prepared native content changed")
            binds = []
            if packaged_engine is not None:
                stage_packaged_engine(*packaged_engine, lane / "galaxy.aarch64")
            elif usb_state is not None:
                stage_executable(fd, lane / "galaxy.aarch64")
            for name in (MEMBERS if usb_state is None and packaged_engine is None else MEMBERS[1:]):
                member = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=fd)
                stack.callback(os.close, member)
                info = os.fstat(member)
                snap = expected[tree.root / name]
                if (descriptor_mount(member) != snap[0].mount_id or info.st_ino != snap[1]
                        or info.st_mode != snap[2] or info.st_uid != snap[3]
                        or info.st_gid != snap[4]):
                    raise PermissionError("Native subtree changed while pinning")
                binds.append(bind_property(Path(f"/proc/{os.getpid()}/fd/{member}"), lane / name))
            if isinstance(tree, TrustedTree) and tree.immutable_content(expected):
                tree.verify_content_root(expected)
            else:
                tree.verify(expected)
            yield lane, binds
    finally:
        # Unit cleanup is performed before reaching here. Never remove an
        # active projection, including any unexpected host namespace mount.
        verify_retired()
        if any(m.target == lane or m.target.is_relative_to(lane) for m in read_mounts()):
            raise PermissionError("Native projection still mounted")
        if not (lane / "unsaved-state").is_file():
            shutil.rmtree(lane)
        else:
            try:
                backup = backup_pending_state(lane, variant)
                print(f"EmuELEC: copia de recuperación nativa: {backup}", flush=True)
            except (OSError, ValueError, RuntimeError) as error:
                print(f"EmuELEC: copia de recuperación no disponible: {error}", flush=True)
            print(f"EmuELEC: datos de Galaxy pendientes en RAM: {lane}/state", flush=True)


class NativeSession(Session):
    """Reuse the existing authenticated selection socket lifecycle, not Cloud IPC."""

    def __init__(self, runtime, content, variant, *, artwork_paused=None, usb_source=None):
        self.runtime, self.runtime_snapshot = runtime
        self.content, self.content_snapshot = content
        self.variant = variant
        self.usb_source = usb_source
        self.usb_credential = None
        self.secret = secrets.token_hex(32)
        self.listener = None
        self.artwork_paused = artwork_paused if artwork_paused is not None else Event()
        key = hashlib.sha256(entry(variant, usb_source.identity if usb_source else None).key.encode()).hexdigest()
        from native_registry import native_identity
        ui_key = hashlib.sha256(native_identity(GALAXY_ID, variant).encode()).hexdigest()
        self.tokens = {key: (GALAXY_ID, variant), ui_key: (GALAXY_ID, variant)}

    @classmethod
    def discover(cls, root, *, content=LOCAL_PORT, artwork_paused=None, verified_runtime=None):
        if not os.path.lexists(root / RECEIPT) or not Path(content).exists():
            return None
        try:
            runtime = (reuse_bundle(root, verified_runtime) if verified_runtime is not None
                       else bundle(root, restore_modes=True))
            tree, expected, variant = content_tree(content, packaged=root / ENGINE in runtime[1])
            mount = expected[tree.root][0]
            if mount.fs == "squashfs" and mount.target == tree.root:
                with runtime[0].open() as (fd, current):
                    if current != runtime[1]:
                        raise PermissionError("Native runtime changed")
                    with os.fdopen(os.open(LAUNCHER, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb") as stream:
                        launcher = stream.read(8 * 1024**2 + 1)
                    if len(launcher) > 8 * 1024**2 or b"SQUASHFS_R01_LOCAL_DATA_V1" not in launcher:
                        raise PermissionError("SQUASHFS_R01 auxiliary launcher not built")
                print("SQUASHFS_R01_LOCAL_ADMISSION=PASS mount_id=" + str(mount.mount_id), flush=True)
        except (OSError, ValueError, RuntimeError) as error:
            print("EmuELEC: R22 native port unavailable: " + str(error), flush=True)
            return None
        return cls(runtime, (tree, expected), variant, artwork_paused=artwork_paused)

    @classmethod
    def discover_usb(cls, root, available, *, artwork_paused=None, verified_runtime=None):
        if not os.path.lexists(root / RECEIPT):
            return None
        candidates = [s for s in available if (s.roms / "ports/smg").is_dir()]
        if len(candidates) != 1:
            if len(candidates) > 1:
                print("EmuELEC: multiple native USB owners; select one USB", flush=True)
            return None
        source = candidates[0]
        try:
            runtime = (reuse_bundle(root, verified_runtime) if verified_runtime is not None
                       else bundle(root, restore_modes=True))
            tree, expected, variant = usb_content(source, packaged=root / ENGINE in runtime[1])
        except (OSError, ValueError, RuntimeError) as error:
            print("EmuELEC: native USB unavailable: " + str(error), flush=True)
            return None
        return cls(runtime, (tree, expected), variant, usb_source=source, artwork_paused=artwork_paused)

    def attach_usb(self, available, credential):
        if self.usb_source is None or self.usb_source not in available:
            raise PermissionError("Native USB source no longer admitted")
        if credential["writable"].get(self.usb_source.identity) != str(self.usb_source.volume):
            raise PermissionError("Native USB persistence unavailable")
        self.content.check_live()
        self.usb_credential = credential

    def live_origin(self, navigation):
        """Native UI hint only for an exact authenticated fallback identity."""
        from live_origin import origin_row
        from native_registry import native_identity
        binding = getattr(navigation, "native_binding", None)
        if self.usb_source is None or binding is None or binding[1] != (GALAXY_ID, self.variant):
            return ()
        marker = hashlib.sha256(native_identity(GALAXY_ID, self.variant).encode()).hexdigest()
        try:
            self.content.check_live()
            return (origin_row("ports", marker, "usb"),)
        except (OSError, ValueError, RuntimeError):
            active = ((getattr(navigation, "native_admitted", None) == binding[0]
                       and getattr(navigation, "native_owner_live", lambda: False)())
                      or (getattr(navigation, "native_pending", None) == binding[0]
                          and getattr(navigation, "native_request_live", lambda: False)()))
            return (origin_row("ports", marker, "cloud", "" if active else "native-hold"),)

    def personal(self):
        if self.usb_credential is None:
            raise PermissionError("Native USB persistence not admitted")
        from native_library import external_personal
        return external_personal(self.usb_credential, self.usb_source.identity, GALAXY_ID, self.variant)

    @contextmanager
    def socket(self):
        endpoint = SELECT_PREFIX + secrets.token_hex(8)
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(endpoint)
            try:
                Path(endpoint).chmod(0o666)
                listener.listen(1)
                listener.setblocking(False)
                self.listener = listener
                credential = {"socket": endpoint, "secret": self.secret, "variant": self.variant}
                if self.usb_source is not None:
                    credential["source"] = self.usb_source.identity
                yield credential
            finally:
                self.listener = None
                Path(endpoint).unlink(missing_ok=True)

    def check_preparing(self, platform):
        platform.check_pvr()
        if (platform.kodi_state() != "stopped" or
                platform.unit_status("masqelec-retro-frontend.service")[0] != "active"):
            raise ProtocolError("Native frontend no longer admitted")
        if self.usb_source is not None:
            self.content.check_live()
        elif isinstance(self.content, TrustedTree):
            self.content.verify_content_root(self.content_snapshot)

    def start_native(self, platform, lane, binds, *, cloud_variant=None, squashfs_reservation=None):
        if cloud_variant is not None and (cloud_variant not in VARIANTS.values() or self.usb_source is not None):
            raise PermissionError("Invalid native Cloud adapter variant")
        if squashfs_reservation is not None:
            from native_mixed import projection_path, SQUASHFS
            if cloud_variant is None:
                raise PermissionError("SquashFS requires a Cloud variant")
            hidden_projection = projection_path(squashfs_reservation, SQUASHFS).parent
        from native_pause_skin import NAME, RUNTIME, key, stage
        try:
            if (RUNTIME / key(self.secret)).is_file():
                stage(RUNTIME, self.secret, lane, frontend_identity(platform))
                print("R26 NATIVE_PAUSE=MONOCHROME", flush=True)
        except (OSError, ValueError, RuntimeError):
            print("R25 NATIVE_PAUSE=FALLBACK", flush=True)
        from controller_profiles import optional_mapping
        mapping = optional_mapping(DATA.parents[1])
        if mapping:
            target = lane / "controller.map"
            with target.open("x", encoding="ascii") as stream:
                stream.write(mapping)
            target.chmod(0o444)
            print("R23 CONTROLLER_MAPPING=ES", flush=True)
        root = platform.root
        aliases = [bind_property(root / (LIB + "libMali.so"), root / (LIB + alias))
                   for alias in ALIASES]
        options = [opt + " -/storage/roms" if opt.startswith("--property=InaccessiblePaths=") else opt
                   for opt in platform.runtime_options(cloud_pilot=True, mixed_game=True)]
        state = ""
        if self.usb_source is not None:
            options = [opt + " -/var/media -/media" if opt.startswith("--property=InaccessiblePaths=") else opt
                       for opt in options]
            options = [opt + f" {lane / 'state'}" if opt.startswith("--property=ReadWritePaths=") else opt
                       for opt in options]
            state = f" {lane / 'state'}"
        if cloud_variant is not None:
            options = [opt + " -/var/media -/media -/run/masqelec-cloud-quiesce"
                       if opt.startswith("--property=InaccessiblePaths=") else opt for opt in options]
            if squashfs_reservation is not None:
                options = [opt + f" -{hidden_projection}" if opt.startswith("--property=InaccessiblePaths=")
                           else opt for opt in options]
            # Existing LOCAL state is writable only in the private StateDirectory.
            # Set noexec on its existing parent before the adapter creates children.
            state = f" {DATA.parents[1]}"
        if (lane / NAME).is_file():
            state += f" {lane / NAME}"
        command = ("/usr/bin/systemd-run", f"--unit={UNIT}", *options,
                      *(f"--property=DeviceAllow=/dev/fb{index} rw" for index in (1, 2, 3)),
                      "--property=BindsTo=masqelec-retro-supervisor.service masqelec-retro-frontend.service",
                      "--property=After=masqelec-retro-supervisor.service masqelec-retro-frontend.service",
                      "--property=StandardOutput=journal", "--property=StandardError=journal",
                      f"--property=NoExecPaths={lane / 'gamedata'} {lane / 'embedded'}{state}",
                      *binds, *aliases,
                      str(root / LAUNCHER), str(lane),
                      *(("cloud-squashfs", cloud_variant, squashfs_reservation.replace("-", ""))
                        if squashfs_reservation is not None else
                        ("cloud", cloud_variant) if cloud_variant is not None else
                        ("usb",) if self.usb_source is not None else ()))
        if squashfs_reservation is not None:
            # systemd-run holds the result even if the successful transient
            # unit is garbage-collected. The existing worker socket still
            # proves the actual game PID before any content is authorized.
            return subprocess.Popen((command[0], "--wait", *command[1:]))
        platform.call(*command)

    def play(self, platform, game, variant, *, report=lambda *_: None, cancelled=lambda: False):
        if game != GALAXY_ID or variant != self.variant:
            return False
        attempted = False
        successful = False
        admission_at = time.monotonic()
        try:
            self.check_preparing(platform)
            report("VALIDATING")
            self.runtime.verify(self.runtime_snapshot)
            if not (isinstance(self.content, TrustedTree)
                    and self.content.immutable_content(self.content_snapshot)):
                self.content.verify(self.content_snapshot)
            # Projection performs the full check before pinning source descriptors.
            if cancelled():
                report("CANCELLING")
                return False
            platform.retire_game_unit()
            options = {}
            if isinstance(self.runtime_snapshot, dict) and self.runtime_snapshot and self.runtime.root / ENGINE in self.runtime_snapshot:
                options["packaged_engine"] = (self.runtime, self.runtime_snapshot)
            personal = None
            if self.usb_source is not None:
                if any(RUN_ROOT.glob("masqelec-native-*/unsaved-state")):
                    raise PermissionError("Uncommitted native USB state remains in RAM")
                personal = self.personal()
                options["usb_state"] = (personal, frontend_identity(platform))
            with projection(self.content, self.content_snapshot, variant, lambda: exited(platform),
                            **options) as (lane, binds):
                try:
                    if personal is not None and cancelled():
                        report("CANCELLING")
                        return False
                    report("LAUNCHING")
                    self.check_preparing(platform)
                    platform.verify_graphics_released()
                    exited(platform)
                    self.runtime.verify(self.runtime_snapshot)
                    attempted = True
                    print(f"R32 PERF phase=native_local_prepare elapsed_ms={(time.monotonic()-admission_at)*1000:.1f}", flush=True)
                    print(f"R22 GALAXY_HANDOFF variant={variant} monotonic={time.monotonic():.3f}", flush=True)
                    if personal is not None:
                        (lane / "unsaved-state").write_text(self.usb_source.identity + "\n")
                    self.start_native(platform, lane, binds)
                    while game_running(platform, lambda: self.check_preparing(platform)):
                        time.sleep(1)
                    exited(platform)
                    successful = platform.property(UNIT, "Result") == "success"
                finally:
                    if attempted:
                        stop_game(platform)
                if personal is not None and successful:
                    pending = lane / "unsaved-state"
                    self.return_phase(platform, report, "SAVING_GAME")
                    if self.usb_source is not None:
                        self.content.check_live()
                    personal.save(lane / "state", roots=STATE_ROOTS)
                    pending.unlink()
                    print("R22 GALAXY_USB_STATE_SAVED", flush=True)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f"EmuELEC: R22 native launch failed: {error}", flush=True)
            if attempted:
                # A failed stop is not a recoverable UI error. Let the
                # supervisor enforce the existing global restoration gate.
                stop_game(platform)
                exited(platform)
            successful = False
        self.return_phase(platform, report, "RESTORING_CATALOG" if successful else "FAILED")
        return successful

@contextmanager
def cloud_projection(offer, selection, runtime, verify_retired):
    """Reuse the local adapter, only bind the reservation's two RO data roots.

    No recursive hash/read of Cloud gamedata; the provider verifies each file
    on open. The staged executable is always the authenticated packaged engine.
    """
    from native_mixed import pin
    tree, snapshot = runtime
    profile = CLOUD_PROFILES[selection.port_id]
    lane = RUN_ROOT / ("masqelec-native-" + secrets.token_hex(8))
    lane.mkdir(mode=0o755)
    lane.chmod(0o755)
    try:
        ram_lane(lane)
        galaxy_audio_profile(lane)
        stage_packaged_engine(tree, snapshot, lane / GAMES[selection.port_id].variants["aarch64"].binary)
        for name in profile.roots:
            (lane / name).mkdir(mode=0o755)
            (lane / name).chmod(0o755)
        for name in STATE_ROOTS:
            (lane / name).symlink_to(DATA / selection.variant / name)
        with pin(offer, profile.roots) as (sources, revalidate):
            yield lane, [bind_property(source, lane / name) for name, source in sources.items()], revalidate
    finally:
        verify_retired()
        if any(m.target == lane or m.target.is_relative_to(lane) for m in read_mounts()):
            raise PermissionError("Native Cloud lane is still mounted")
        if not (lane / "unsaved-state").exists():
            shutil.rmtree(lane)


class NativeCloudEngineDenied(PermissionError):
    code = "NATIVE_ENGINE_NOT_ACCREDITED"

    def __init__(self, digest):
        super().__init__("Native Cloud engine is not an accredited build")
        # Only a verified digest may be emitted; never paths or payloads.
        self.digest = digest if isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest) else "MISSING"


class CloudNativeSession(NativeSession):
    """Experimental G8C consumer using the existing ROM gate and native adapter.

    Only the root mixed-session owner constructs an enabled candidate after
    explicit capability/view admission; state uses the private LOCAL namespace.
    """
    def __init__(self, client, journal, selection, runtime, *, admission_guard, enabled=False, adaptive_poll=False):
        from native_mixed import Reservation, SQUASHFS
        # The existing adapter is the only one physically registered.
        if selection.port_id != GALAXY_ID:
            raise ValueError("No native launch adapter registered")
        super().__init__(runtime, (None, None), selection.variant)
        self.selection = selection
        self.reservation = Reservation(client, journal, selection)
        self.admission_guard = admission_guard
        self.enabled = enabled
        self.adaptive_poll = adaptive_poll and selection.transport == SQUASHFS

    @classmethod
    def discover_candidate(cls, root, client, journal, selection, *, admission_guard, enabled=False,
                           verified_runtime=None):
        if not enabled:
            return None
        runtime = (reuse_bundle(root, verified_runtime) if verified_runtime is not None
                   else bundle(root, restore_modes=True))
        candidate = cls(client, journal, selection, runtime,
                        admission_guard=admission_guard, enabled=True,
                        # SquashFS grant is fenced by Cloud to MASTER NG.
                        adaptive_poll=True)
        candidate.verify_launcher()
        # The signed catalogue identifies the original adapter, not the
        # locally relinked engine. Check the fixed local release identities
        # after bundle() authenticated the actual ELF and the receipt.
        with candidate.runtime.open() as (fd, current):
            if current != candidate.runtime_snapshot:
                raise PermissionError("Native runtime changed")
            with os.fdopen(os.open("SHA256SUMS", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb") as stream:
                engine_digest = parse_manifest(stream.read(262145)).get(ENGINE)
        candidate.runtime.verify(candidate.runtime_snapshot)
        release = cloud_engine_release(selection.port_id, "Amlogic-ng.arm", "aarch64", engine_digest)
        if release is None:
            raise NativeCloudEngineDenied(engine_digest)
        print(f"R26 NATIVE_ENGINE=PASS release={release} sha256={engine_digest}", flush=True)
        return candidate

    def verify_launcher(self):
        # A previous runtime may have the same accredited engine but not the
        # new attach-capable launcher. Never use it against a Cloud projection.
        self.runtime.verify(self.runtime_snapshot)
        if self.runtime.root / ENGINE not in self.runtime_snapshot:
            raise PermissionError("Native Cloud requires the packaged engine")
        with self.runtime.open() as (fd, current):
            if current != self.runtime_snapshot:
                raise PermissionError("Native runtime changed")
            with os.fdopen(os.open(LAUNCHER, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb") as launcher:
                data = launcher.read(8 * 1024**2 + 1)
            if len(data) > 8 * 1024**2 or not all(marker in data for marker in (
                    b"R26_N23_NATIVE_ATTACH_V1", b"R26_N23_INTERNAL_STATE_V1")):
                raise PermissionError("Native Cloud internal-state attach launcher is not built")
            from native_mixed import SQUASHFS
            if self.selection.transport == SQUASHFS and b"R33_NATIVE_SQUASHFS_V1" not in data:
                raise PermissionError("Native SquashFS launcher is not built")

    def check_preparing(self, platform):
        super().check_preparing(platform)
        if Path(platform.root) != self.runtime.root or self.admission_guard() is not True:
            raise PermissionError("Native Cloud download/admission barrier revoked")

    def _confirm_remote_status(self, future, platform, revalidate, waiter):
        from native_mixed import NativeStatusRace
        try:
            return self.reservation.confirm_running(future.result(), adaptive=True)
        except NativeStatusRace as error:
            if game_running(platform, lambda: self.check_preparing(platform)):
                if waiter is None or platform.unit_status(UNIT) != ("deactivating", "0"):
                    raise
                waiter.wait(timeout=1)
                if game_running(platform, lambda: self.check_preparing(platform)):
                    raise
            revalidate()
            exited(platform)
            print("R33 FIX1 STATUS_EXIT_RACE reason=" + error.code, flush=True)
            return None
        except ProtocolError as error:
            if error.code not in {"BUSY_NOT_DISPATCHED", "CONTROLLER_UNAVAILABLE",
                                   "IPC_UNCERTAIN", "DISPATCH_UNCERTAIN"}:
                raise
            return False

    def _watch_adaptive(self, platform, revalidate, cancelled, waiter):
        """One outstanding status, local guard at 1s, monotonic lease fence."""
        r = self.reservation
        clock = r.client.clock
        interval = r.running_interval()
        due = r.running_confirmed_at + interval
        print(f"R33 FIX2 RUNNING_STATUS interval_s={interval}", flush=True)
        pending = None
        # The worker owns only the single read; all state changes and local
        # checks remain on the supervisor thread. Never race release with status.
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="native-status") as worker:
            try:
                while game_running(platform, lambda: self.check_preparing(platform)):
                    if cancelled():
                        raise ProtocolError("Native frontend disconnected")
                    revalidate()
                    now = clock()
                    if now >= r.running_deadline():
                        print("R33 FIX2 RUNNING_STATUS lease_unconfirmed", flush=True)
                        raise ProtocolError("Native running lease unconfirmed", code="NATIVE_RECOVERY_PENDING")
                    if pending is not None and pending.done():
                        outcome = self._confirm_remote_status(pending, platform, revalidate, waiter)
                        pending = None
                        if outcome is None:
                            break
                        next_interval = r.running_interval() if outcome else 1
                        if next_interval != interval:
                            print(f"R33 FIX2 RUNNING_STATUS interval_s={next_interval}", flush=True)
                        interval = next_interval
                        due = clock() + interval
                    if pending is None and clock() >= due:
                        pending = worker.submit(r.fetch_running)
                    # Observe the motor and projection even while IPC is blocked.
                    delay = min(1, r.running_deadline() - clock())
                    if pending is None:
                        delay = min(delay, due - clock())
                    if delay > 0:
                        time.sleep(delay)
                # No new queries after local terminates. Drain only the one
                # already submitted, then let the existing release path run.
                if pending is not None:
                    self._confirm_remote_status(pending, platform, revalidate, waiter)
            except BaseException:
                # Request local stop before joining a potentially stalled IPC.
                stop_game(platform)
                raise

    def watch_running(self, platform, revalidate, cancelled, waiter=None):
        """Keep local checks separate from the remote lease (R33-FIX2 for SquashFS).

        Only the exact authenticated exit-race denial is eligible for a fresh
        local terminal proof. No transport, identity or integrity error is masked.
        """
        if self.adaptive_poll:
            self._watch_adaptive(platform, revalidate, cancelled, waiter)
        else:
            self._watch_legacy_running(platform, revalidate, cancelled, waiter)
        exited(platform)
        self.check_preparing(platform)
        if waiter is not None:
            status = waiter.wait(timeout=5)
            print("R33 FIX1 NATIVE_EXIT=" + ("SUCCESS" if status == 0 else "FAILED"), flush=True)
            return status == 0
        return platform.property(UNIT, "Result") == "success"

    def _watch_legacy_running(self, platform, revalidate, cancelled, waiter):
        from native_mixed import NativeStatusRace
        while game_running(platform, lambda: self.check_preparing(platform)):
            if cancelled():
                raise ProtocolError("Native frontend disconnected")
            try:
                self.reservation.check_running()
            except NativeStatusRace as error:
                if game_running(platform, lambda: self.check_preparing(platform)):
                    # systemd can be between main-process exit and unit
                    # retirement. Never wait out a refusal for a live motor.
                    if waiter is None or platform.unit_status(UNIT) != ("deactivating", "0"):
                        raise
                    waiter.wait(timeout=1)
                    if game_running(platform, lambda: self.check_preparing(platform)):
                        raise
                # Revalidate the still-pinned projection even on a racing exit.
                revalidate()
                exited(platform)
                print("R33 FIX1 STATUS_EXIT_RACE reason=" + error.code, flush=True)
                break
            # This also runs on a bounded BUSY reply, independent of the lease.
            revalidate()
            time.sleep(1)

    def play_candidate(self, platform, *, report=lambda *_: None, cancelled=lambda: False):
        if not self.enabled:
            return False
        from gaming_session import accept_attachment
        from native_mixed import SQUASHFS, SQ_LIMITS
        squashfs = self.selection.transport == SQUASHFS
        attempted = False
        stage = "preparation"
        failure = None
        success = False
        waiter = None
        try:
            self.check_preparing(platform)
            self.verify_launcher()
            stage = "recovery"
            platform.retire_game_unit()
            stage = "preparation"
            report("VALIDATING" if squashfs else "PREPARING_CLOUD")
            phase = self.reservation.prepare()
            deadline = time.monotonic() + (SQ_LIMITS["prepare_timeout_seconds"] if squashfs else 90)
            def show_progress():
                if squashfs and self.reservation.progress is not None:
                    p = self.reservation.progress
                    print("R33 SQUASHFS_PROGRESS phase={phase} verified={bytes_verified} "
                          "required={bytes_required} total={bytes_total} background_rate={background_rate}".format(**p), flush=True)
                    report("SQUASHFS_PREPARING", p)
            show_progress()
            while phase == "PREPARING":
                self.check_preparing(platform)
                user_cancel = cancelled()
                if user_cancel or time.monotonic() >= deadline:
                    report("CANCELLING")
                    stage = "recovery"
                    self.reservation.retire(platform, operation="cancel")
                    if not user_cancel:
                        self.return_phase(platform, report, "CACHE_PREPARATION_TIMEOUT")
                    return False
                time.sleep(SQ_LIMITS["status_poll_ms"] / 1000 if squashfs else 0.25)
                phase = self.reservation.poll_preparation()
                show_progress()
            if phase == "CANCELLED":
                print("R33 SQUASHFS_CANCELLED reason=" + (self.reservation.reason or "FAILED"), flush=True)
                stage = "recovery"
                self.reservation.retire(platform, operation="cancel")
                self.return_phase(platform, report, "USB_REQUIRED" if self.reservation.reason == "USB_REQUIRED" else "FAILED")
                return False
            if cancelled():
                report("CANCELLING")
                stage = "recovery"
                self.reservation.retire(platform, operation="cancel")
                return False
            report("HANDOFF")
            self.check_preparing(platform)
            platform.verify_graphics_released()
            offer = self.reservation.handoff()
            if cancelled():
                report("CANCELLING")
                stage = "recovery"
                self.reservation.retire(platform, operation="cancel" if squashfs else "reconcile")
                return False
            with cloud_projection(offer, self.selection, (self.runtime, self.runtime_snapshot),
                                  lambda: exited(platform)) as (lane, binds, revalidate):
                try:
                    self.check_preparing(platform)
                    revalidate()
                    report("LAUNCHING")
                    platform.verify_graphics_released()
                    with socket.socket(socket.AF_UNIX) as listener:
                        endpoint = lane / "attachment"
                        listener.bind(str(endpoint))
                        endpoint.chmod(0o666)
                        listener.listen(1)
                        attempted = True
                        waiter = self.start_native(platform, lane, binds, cloud_variant=self.selection.variant,
                                          **({"squashfs_reservation": self.selection.reservation} if squashfs else {}))
                        if squashfs and waiter is None:
                            raise ProtocolError("Missing systemd launch receipt")
                        accept_attachment(platform, listener, lambda: self.reservation.attach(revalidate))
                    stage = "execution"
                    success = self.watch_running(platform, revalidate, cancelled, waiter)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    failure = stage
                    print("R33 FIX1 NATIVE_FAILURE stage=" + stage + " type=" + type(error).__name__, flush=True)
                finally:
                    stage = "recovery"
                    if attempted:
                        stop_game(platform)
                    if waiter is not None:
                        # A pending start/stop client is not a retired game.
                        # If it cannot be reaped, preserve the native journal.
                        waiter.wait(timeout=5)
                        exited(platform)
            # Do not retry an uncertain release as a generic cancellation.
            if self.reservation.phase == "RUNNING" and (squashfs or failure is None):
                self.reservation.retire(platform, operation="release")
            elif squashfs and self.reservation.phase in {"PREPARING", "PREPARED", "OFFERED"}:
                self.reservation.retire(platform, operation="cancel")
            elif self.reservation.journal.state.get("mixed_reservation"):
                raise ProtocolError("Native reservation pending reconciliation", code="NATIVE_RECOVERY_PENDING")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print("R33 FIX1 NATIVE_FAILURE stage=" + stage + " type=" + type(error).__name__, flush=True)
            try:
                if attempted:
                    stop_game(platform)
                if stage != "recovery" and squashfs and self.reservation.phase in {"PREPARING", "PREPARED", "OFFERED"}:
                    self.reservation.retire(platform, operation="cancel")
                elif self.reservation.journal.state.get("mixed_reservation") or stage == "recovery":
                    raise ProtocolError("Native reservation pending reconciliation", code="NATIVE_RECOVERY_PENDING")
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as cleanup:
                self.return_phase(platform, report, "RECOVERY_FAILED")
                raise ProtocolError("Native recovery unconfirmed", code="NATIVE_RECOVERY_PENDING") from cleanup
            self.return_phase(platform, report, "FAILED")
            return False
        self.return_phase(platform, report, "FAILED" if failure == "preparation" else
                          "RESTORING_CATALOG" if success and failure is None else "EXECUTION_FAILED")
        return success and failure is None
