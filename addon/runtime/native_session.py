"""One local, explicitly admitted native port, independent of the Cloud provider.

The existing game unit, selection framing, graphics barriers and recovery
remain responsible for the lifecycle. Neither ES nor local content supplies
a command, executable path, environment or systemd property.
"""
from contextlib import contextmanager, ExitStack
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

from gaming_session import Session, UNIT, bind_property, exited, stop_game
from gaming_v1 import ProtocolError
from library import Entry
from native_registry import GALAXY_ID, GAMES, elf_abi
from native_runtime import ALIASES, LAUNCHER, LIB, RECEIPT, bundle
from path_trust import TrustedTree, descriptor_mount, read_mounts

LOCAL_PORT = Path("/storage/roms/ports/smg")
CREDENTIAL = Path("/run/credentials/masqelec-retro-frontend.service/native-selection")
DATA = Path("/var/lib/masqelec_retro/native-ports") / GALAXY_ID
SELECT_PREFIX = "/run/masqelec-native-select-"
VARIANTS = {"RMGE01 revision 0, setup 1": "RMGE01-r0-s1",
            "RMGP01 revision 0, setup 1": "RMGP01-r0-s1"}
MEMBERS = ("galaxy.aarch64", "gamedata", "embedded")


def entry(variant):
    if variant not in VARIANTS.values():
        raise ValueError("Invalid Galaxy variant")
    return Entry("native-local:" + GALAXY_ID + ":" + variant, "ports",
                 GAMES[GALAXY_ID].title, "native-local",
                 Path("/run/masqelec-native-entry") / (GALAXY_ID + ".native"),
                 "NATIVE_LOCAL", True)


def selection(path=CREDENTIAL):
    # The systemd credential is private to the admitted frontend. No path
    # received in it is used for file access except this fixed socket name.
    with path.open("rb") as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise ValueError("Oversized native credential")
    value = json.loads(raw)
    if (not isinstance(value, dict) or set(value) != {"socket", "secret", "variant"}
            or not isinstance(value["socket"], str)
            or not re.fullmatch(SELECT_PREFIX + "[0-9a-f]{16}", value["socket"])
            or not isinstance(value["secret"], str) or not re.fullmatch("[0-9a-f]{64}", value["secret"])):
        raise ValueError("Invalid native credential")
    return entry(value["variant"])


def content_tree(path):
    tree = TrustedTree(path, ("galaxy.aarch64", "gamedata/.prepared"),
                       scan=("gamedata", "embedded"))
    expected = tree.verify()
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
    marker = path / "gamedata/.prepared"
    if marker.stat().st_size > 64:
        raise ValueError("Invalid prepared Galaxy marker")
    variant = VARIANTS.get(marker.read_text(encoding="ascii").strip())
    if not variant:
        raise ValueError("Unaccredited Galaxy data revision")
    binary = path / "galaxy.aarch64"
    with binary.open("rb") as stream:
        if elf_abi(stream.read(64)) != "aarch64":
            raise ValueError("Wrong Galaxy ABI")
        stream.seek(0)
        if hashlib.file_digest(stream, "sha256").hexdigest() != GAMES[GALAXY_ID].variants["aarch64"].sha256:
            raise ValueError("Unaccredited Galaxy executable")
    tree.verify(expected)
    return tree, expected, variant


@contextmanager
def projection(tree, expected, variant, verify_retired):
    """Pin the two trees and the executable by descriptor (three RO binds)."""
    lane = Path("/run") / ("masqelec-native-" + secrets.token_hex(8))
    lane.mkdir(mode=0o755)
    lane.chmod(0o755)
    try:
        # No files or trees are copied. Only empty mount targets are made.
        (lane / "galaxy.aarch64").touch(mode=0o644, exist_ok=False)
        for directory in ("gamedata", "embedded"):
            (lane / directory).mkdir(mode=0o755)
            (lane / directory).chmod(0o755)
        for directory in ("saves", "shadercache"):
            (lane / directory).symlink_to(DATA / variant / directory)
        with ExitStack() as stack:
            fd, current = stack.enter_context(tree.open())
            if current != expected:
                raise PermissionError("Prepared native content changed")
            binds = []
            for name in MEMBERS:
                member = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=fd)
                stack.callback(os.close, member)
                info = os.fstat(member)
                snap = expected[tree.root / name]
                if (descriptor_mount(member) != snap[0].mount_id or info.st_ino != snap[1]
                        or info.st_mode != snap[2] or info.st_uid != snap[3]
                        or info.st_gid != snap[4]):
                    raise PermissionError("Native subtree changed while pinning")
                binds.append(bind_property(Path(f"/proc/{os.getpid()}/fd/{member}"), lane / name))
            tree.verify(expected)
            yield lane, binds
    finally:
        # Unit cleanup is performed before reaching here. Never remove an
        # active projection, including any unexpected host namespace mount.
        verify_retired()
        if any(m.target == lane or m.target.is_relative_to(lane) for m in read_mounts()):
            raise PermissionError("Native projection still mounted")
        shutil.rmtree(lane)


class NativeSession(Session):
    """Reuse the existing authenticated selection socket lifecycle, not Cloud IPC."""

    def __init__(self, runtime, content, variant, *, artwork_paused=None):
        self.runtime, self.runtime_snapshot = runtime
        self.content, self.content_snapshot = content
        self.variant = variant
        self.secret = secrets.token_hex(32)
        self.listener = None
        self.artwork_paused = artwork_paused if artwork_paused is not None else Event()
        key = hashlib.sha256(entry(variant).key.encode()).hexdigest()
        self.tokens = {key: (GALAXY_ID, variant)}

    @classmethod
    def discover(cls, root, *, content=LOCAL_PORT, artwork_paused=None):
        if not os.path.lexists(root / RECEIPT):
            return None
        try:
            runtime = bundle(root, restore_modes=True)
            tree, expected, variant = content_tree(content)
        except (OSError, ValueError, RuntimeError) as error:
            print("EmuELEC: R22 native port unavailable: " + str(error), flush=True)
            return None
        return cls(runtime, (tree, expected), variant, artwork_paused=artwork_paused)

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
                yield {"socket": endpoint, "secret": self.secret, "variant": self.variant}
            finally:
                self.listener = None
                Path(endpoint).unlink(missing_ok=True)

    def check_preparing(self, platform):
        platform.check_pvr()
        if (platform.kodi_state() != "stopped" or
                platform.unit_status("masqelec-retro-frontend.service")[0] != "active"):
            raise ProtocolError("Native frontend no longer admitted")

    def start_native(self, platform, lane, binds):
        root = platform.root
        aliases = [bind_property(root / (LIB + "libMali.so"), root / (LIB + alias))
                   for alias in ALIASES]
        options = [opt + " -/storage/roms" if opt.startswith("--property=InaccessiblePaths=") else opt
                   for opt in platform.runtime_options(cloud_pilot=True, mixed_game=True)]
        platform.call("/usr/bin/systemd-run", f"--unit={UNIT}", *options,
                      *(f"--property=DeviceAllow=/dev/fb{index} rw" for index in (1, 2, 3)),
                      "--property=BindsTo=masqelec-retro-supervisor.service masqelec-retro-frontend.service",
                      "--property=After=masqelec-retro-supervisor.service masqelec-retro-frontend.service",
                      "--property=StandardOutput=journal", "--property=StandardError=journal",
                      f"--property=NoExecPaths={lane / 'gamedata'} {lane / 'embedded'}",
                      *binds, *aliases,
                      str(root / LAUNCHER), str(lane))

    def play(self, platform, game, variant, *, report=lambda *_: None, cancelled=lambda: False):
        if game != GALAXY_ID or variant != self.variant:
            return False
        attempted = False
        successful = False
        try:
            self.check_preparing(platform)
            report("VALIDATING")
            self.runtime.verify(self.runtime_snapshot)
            self.content.verify(self.content_snapshot)
            if cancelled():
                report("CANCELLING")
                return False
            platform.retire_game_unit()
            with projection(self.content, self.content_snapshot, variant, lambda: exited(platform)) as (lane, binds):
                try:
                    report("LAUNCHING")
                    self.check_preparing(platform)
                    platform.verify_graphics_released()
                    exited(platform)
                    self.runtime.verify(self.runtime_snapshot)
                    attempted = True
                    print(f"R22 GALAXY_HANDOFF variant={variant} monotonic={time.monotonic():.3f}", flush=True)
                    self.start_native(platform, lane, binds)
                    while platform.unit_status(UNIT)[0] in {"active", "activating", "deactivating"}:
                        self.check_preparing(platform)
                        time.sleep(1)
                    exited(platform)
                    successful = platform.property(UNIT, "Result") == "success"
                finally:
                    if attempted:
                        stop_game(platform)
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
