"""Launch one verified Cloud GBA file in the existing isolated runtime."""

import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parents[1]))

from r13.gaming_mixed import IDENTIFIER, MAX_ROM, SHA256, matches
from r13.gaming_v1 import uuid_text
from r13.path_trust import descriptor_mount, read_mounts
from r14.profiles import state_directory
from r15.dispatch import ABI, artifacts, private_workspace, retroarch

UNIT = "masqelec-retro-game.service"
HANDOFF = Path("/run/masqelec-mixed-game")
CREDENTIAL = Path("/run/credentials") / UNIT / "mixed-game"


def verify_content(path, length, digest):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        info = os.fstat(stream.fileno())
        mounts = [row for row in read_mounts() if row.target == path]
        if (len(mounts) != 1 or mounts[0].mount_id != descriptor_mount(stream.fileno())
                or not mounts[0].readonly or not os.fstatvfs(stream.fileno()).f_flag & os.ST_RDONLY
                or not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) != 0o444 or info.st_size != length
                or hashlib.file_digest(stream, "sha256").hexdigest() != digest):
            raise PermissionError("El objeto preparado de GamingCloud no pasó la verificación")


def launch(root):
    with CREDENTIAL.open("rb") as stream:
        ticket = json.loads(stream.read(4097))
    if (ticket.get("boot") != Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            or ticket.get("system") != "gba" or not uuid_text(ticket.get("reservation"))
            or not uuid_text(ticket.get("library")) or not matches(IDENTIFIER, ticket.get("game"))
            or not matches(SHA256, ticket.get("generation")) or not matches(SHA256, ticket.get("sha256"))
            or type(ticket.get("bytes")) is not int or not 0 < ticket["bytes"] <= MAX_ROM):
        raise ValueError("Credencial de GamingCloud inválida")
    lane = HANDOFF / ticket["reservation"]
    content = lane / "content.gba"
    verify_content(content, ticket["bytes"], ticket["sha256"])
    plan = json.loads((root / "r15-engines.json").read_bytes())
    if plan["platform"] != "Amlogic-ng.arm":
        raise ValueError("GamingCloud de laboratorio requiere NG")
    abi, records = ABI[plan["platform"]], plan["sha256"]
    binary = artifacts(root, records, "bin/retroarch", abi)
    core = artifacts(root, records, "cores/mgba_libretro.so", abi)
    conf = artifacts(root, records, "config/nes.cfg")
    home = state_directory(os.environ["MASQELEC_DATA"])
    key = hashlib.sha256(f'{ticket["library"]}:gba:{ticket["game"]}'.encode()).hexdigest()
    workspace = private_workspace(home, key)
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(15)
        peer.connect(str(lane / "attachment"))
        peer.sendall(b"V")
        if peer.recv(1) != b"R":
            raise PermissionError("Cloud no acreditó la unidad de juego")
    environment = {**os.environ, "HOME": str(workspace), "XDG_DATA_HOME": str(workspace),
                   "XDG_CONFIG_HOME": str(workspace), "LD_LIBRARY_PATH": str(root / "lib")}
    return retroarch([str(binary), "--config", str(conf), "-L", str(core)], content,
                     workspace, home, environment, "mgba", {}, subprocess.run)


if __name__ == "__main__":
    try:
        sys.exit(launch(Path(__file__).absolute().parents[2]))
    except (OSError, ValueError, KeyError) as error:
        print(f"EmuELEC GamingCloud: {error}", flush=True)
        sys.exit(2)
