"""The single NG pilot selection and its private runtime handoff."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from uuid import UUID

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parents[1]))

from r13.path_trust import descriptor_mount, read_mounts, TrustedTree
from r14.profiles import state_directory
from r15.dispatch import ABI, artifacts, private_workspace, retroarch


REVISION = "622f59141d519f850b69750dc85ec700c6542d68"
GENERATION = "d65160bcefd8f4d0c5c45ffc8181ed5734c2b8608548146f1d64209e790f3c64"
LIBRARY = "11111111-2222-4333-8444-555555555555"
KEY_ID = "r47-master-ng-lab"
PUBLIC_KEY = b"""-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEApHTHx/Ps/z8JkzXgY7OOoOTYytmtcqAre4k+KbcDSkA=
-----END PUBLIC KEY-----
"""
SYSTEM = "gba"
GAME = "advance-wars-2-e"
RESOURCE = "advance-wars-2-e-gba"
ROM = {
    "kind": "rom",
    "strategy": "LOCAL_PREPARATION",
    "path": "roms/gba/Advance Wars 2 [E].gba",
    "bytes": 8 * 1024 * 1024,
    "sha256": "47f63f36e4a4d33fc19c3b534984f0975736591d99c05904c8d4b1aa8993ecd3",
}
PLATFORM = "Amlogic-ng.arm"
ENGINE_FILES = {
    "bin/retroarch": "52b2ffa869e0ac15421b1a4d2155e63f2dcc5a225d135ae8054ab410e0ced694",
    "cores/mgba_libretro.so": "faf2ce85dc306401c3ba7b535bfd09b672d8e23f13ad4d41fdd0f3902f498210",
    "config/nes.cfg": "b5f1c67571eea92a8772451ece3d3741a14cb515daeed38528cc4de867eb75e9",
}
BLOCKED = "CLOUD_RESOURCE_UNVERIFIED"
CONTENT = Path("/run/masqelec-r22/advance-wars-2.gba")
CREDENTIAL = Path("/run/credentials/masqelec-retro-frontend.service/r22-selection")
BOOT = Path("/proc/sys/kernel/random/boot_id")
CACHE_OBJECT = Path("/storage/.config/masqelec/gaming-r48/gaming-resources-v1/objects") / ROM["sha256"]


def selection(boot, session):
    if not all(isinstance(value, str) and str(UUID(value)) == value for value in (boot, session)):
        raise ValueError(BLOCKED)
    return {"boot_id": boot, "session_id": session, "generation": GENERATION,
            "system": SYSTEM, "game": GAME, "resource": RESOURCE}


def validate_selection(receipt, boot):
    if not isinstance(receipt, dict) or receipt != selection(boot, receipt.get("session_id")):
        raise ValueError(BLOCKED)


def cloud_handoff(raw, boot, session):
    receipt = selection(boot, session)
    if len(raw) > 1024 or json.loads(raw) != {
        "boot": boot, "session": session, "generation": GENERATION, "resource": RESOURCE,
        "source": str(CACHE_OBJECT), "target": str(CONTENT), "bytes": ROM["bytes"], "sha256": ROM["sha256"],
    }:
        raise ValueError(BLOCKED)
    return receipt


def bind_option(source):
    """Build the single file bind from a Cloud-pinned local cache object."""
    if source != CACHE_OBJECT:
        raise ValueError(BLOCKED)
    snapshot = TrustedTree(source.parent, (source.name,)).verify()
    if (stat.S_IMODE(snapshot[source.parent][2]) != 0o700
            or stat.S_IMODE(snapshot[source][2]) != 0o444):
        raise PermissionError(BLOCKED)
    return f"--property=BindReadOnlyPaths={source}:{CONTENT}:norbind"


def prepare_target():
    CONTENT.parent.mkdir(mode=0o755, exist_ok=True)
    directory = os.open(CONTENT.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parent = os.fstat(directory)
        if parent.st_uid != 0 or stat.S_IMODE(parent.st_mode) != 0o755:
            raise PermissionError(BLOCKED)
        flags = os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(CONTENT.name, flags, 0o400, dir_fd=directory)
        try:
            info = os.fstat(fd)
            if (info.st_uid != 0 or not stat.S_ISREG(info.st_mode) or info.st_size
                    or stat.S_IMODE(info.st_mode) != 0o400):
                raise PermissionError(BLOCKED)
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def verify_content():
    fd = os.open(CONTENT, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        mounted = [row for row in read_mounts() if row.target == CONTENT]
        if (len(mounted) != 1 or mounted[0].mount_id != descriptor_mount(fd) or not mounted[0].readonly
                or not os.fstatvfs(fd).f_flag & os.ST_RDONLY or not stat.S_ISREG(info.st_mode)
                or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o444 or info.st_size != ROM["bytes"]
                or hashlib.file_digest(stream, "sha256").hexdigest() != ROM["sha256"]):
            raise PermissionError(BLOCKED)


def engine_files(runtime):
    registry = json.loads((runtime / "r15-engines.json").read_bytes())
    if registry["platform"] != PLATFORM or (runtime / "platform.txt").read_text().strip() != PLATFORM:
        raise ValueError("The pilot requires the NG runtime")
    if any(registry["sha256"].get(name) != checksum for name, checksum in ENGINE_FILES.items()):
        raise ValueError("Unexpected R22 engine registry")
    return [artifacts(runtime, ENGINE_FILES, name, ABI[PLATFORM] if name != "config/nes.cfg" else None)
            for name in ENGINE_FILES]


def launch(runtime, home, *, run=subprocess.run):
    with CREDENTIAL.open("rb") as stream:
        payload = stream.read(1025)
    if len(payload) > 1024:
        raise ValueError(BLOCKED)
    validate_selection(json.loads(payload), BOOT.read_text().strip())
    verify_content()
    binary, core, config = engine_files(runtime)
    state = state_directory(home)
    key = hashlib.sha256(f"{LIBRARY}:{SYSTEM}:{GAME}".encode()).hexdigest()
    workspace = private_workspace(state, key)
    environment = {**os.environ, "HOME": str(workspace), "XDG_DATA_HOME": str(workspace),
                   "XDG_CONFIG_HOME": str(workspace), "LD_LIBRARY_PATH": str(runtime / "lib")}
    for variable in ("LD_PRELOAD", "LD_AUDIT", "GLIBC_TUNABLES"):
        environment.pop(variable, None)
    return retroarch([str(binary), "--config", str(config), "-L", str(core)], CONTENT,
                     workspace, state, environment, "mgba", {}, run)


if __name__ == "__main__":
    sys.exit(launch(Path(__file__).absolute().parents[2], os.environ["MASQELEC_DATA"]))
