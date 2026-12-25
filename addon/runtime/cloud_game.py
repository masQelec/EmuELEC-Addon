"""Launch one verified Cloud GBA file in the existing isolated runtime."""

import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

from gaming_mixed import IDENTIFIER, MAX_ROM, SHA256, matches
from gaming_v1 import uuid_text
import arcade_cache
from path_trust import descriptor_mount, read_mounts
from profiles import state_directory
from dispatcher import ABI, artifacts, private_workspace, retroarch
from engines import GATED, LIBRETRO
from remote_content import FORMATS, verify_bound, snapshot as bound_snapshot
from direct_content import (SINGLE, engine as direct_engine, validate_offer, verify_descriptor,
                            revision as signed_revision, MAX_TECHNICAL, MAX_DESCRIPTOR, projected_path)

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
        raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError("Credencial de GamingCloud demasiado grande")
        ticket = json.loads(raw)
    direct = ticket.get("strategy") == "DIRECT_CONTENT"
    remote = ticket.get("strategy") == "REMOTE_READ"
    system = ticket.get("system")
    extended = ticket.get("extended_format")
    remote_formats = (FORMATS.get(system, ()) if extended is None else
                      (extended,) if extended in SINGLE.get(system, (None, ()))[1] else ())
    if (ticket.get("boot") != Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            or (not direct and (not remote_formats if remote else system != "gba"))
            or not uuid_text(ticket.get("reservation"))
            or not uuid_text(ticket.get("library")) or not matches(IDENTIFIER, ticket.get("game"))
            or not matches(SHA256, ticket.get("generation"))
            or type(ticket.get("bytes")) is not int or ticket["bytes"] <= 0
            or (not remote and not direct and
                    (ticket["bytes"] > MAX_ROM or not matches(SHA256, ticket.get("sha256"))))):
        raise ValueError("Credencial de GamingCloud inválida")
    lane = HANDOFF / ticket["reservation"]
    approved_bios = None
    if direct:
        if ticket.get("content_set") is not True:
            raise ValueError("Oferta directa sin autorización")
        signed_files = ticket.get("files")
        if not isinstance(signed_files, list):
            raise ValueError("Recursos Cloud inválidos")
        bare = [{key: value for key, value in item.items() if key != "identity"}
                for item in signed_files if isinstance(item, dict)]
        if len(bare) != len(signed_files):
            raise ValueError("Recurso Cloud mal formado")
        offer = dict(mode="DIRECT_CONTENT", content_set=True,
                     content_digest=ticket.get("content_digest"), romset=ticket.get("romset"),
                     files=bare, entrypoint=ticket.get("entrypoint"),
                     source=str(Path("/storage/emulators") / str(ticket.get("entrypoint"))))
        kwargs = dict(system=system, fmt=Path(str(ticket.get("entrypoint"))).suffix.lower().lstrip("."),
                      romset=ticket.get("romset"), prepared_bytes=ticket["bytes"],
                      content_digest=ticket.get("content_digest"))
        cached = "cache_digest" in ticket
        if cached:
            if not uuid_text(ticket.get("session")):
                raise ValueError("Credencial arcade sin sesión válida")
            detail = arcade_cache.validate_cached_offer(offer, boot=ticket["boot"],
                        session=ticket["session"], reservation=ticket["reservation"],
                        digest=ticket["cache_digest"], **kwargs)
        else:
            detail = validate_offer(offer, **kwargs)
        approved_bios, descriptions = [], []
        for record in signed_files:
            keys = {"path", "kind", "bytes", "revision", "sha256", "strategy", "identity"}
            if cached and "backing" in record:
                keys.add("backing")
            if set(record) != keys:
                raise ValueError("Recurso Cloud sin identidad verificada")
            bound = projected_path(lane, system, record["path"], record["kind"])
            if "backing" in record:
                if record["identity"] != arcade_cache.backing_identity(record["backing"], record["bytes"]):
                    raise PermissionError("Identidad del descriptor arcade alterada")
                arcade_cache.verify_cached_bound(bound, record)
            else:
                verify_bound(bound, record["bytes"], record["identity"])
                if signed_revision(record["path"], record["bytes"], record["identity"][3]) != record["revision"]:
                    raise PermissionError("Revisión de recurso Cloud alterada")
            if record["kind"] == "bios" or (record["kind"] == "primary"
                                           and bound.suffix.lower() in {".cue", ".gdi"}):
                limit = MAX_TECHNICAL if record["kind"] == "bios" else MAX_DESCRIPTOR
                if record["bytes"] > limit:
                    raise ValueError("Recurso técnico Cloud demasiado grande")
                with bound.open("rb") as stream:
                    content_bytes = stream.read(limit + 1)
                verify_bound(bound, record["bytes"], record["identity"])
                if (len(content_bytes) != record["bytes"]
                        or hashlib.sha256(content_bytes).hexdigest() != record["sha256"]):
                    raise PermissionError("Hash del recurso técnico Cloud inválido")
                if record["kind"] == "bios":
                    approved_bios.append((record["path"].removeprefix("bios/"), content_bytes))
                else:
                    descriptions.append((record["path"], content_bytes))
        for path, data in descriptions:
            verify_descriptor(path, bare, data)
        if sum(len(data) for _, data in approved_bios) > MAX_TECHNICAL:
            raise ValueError("Presupuesto global BIOS superado")
        content = projected_path(lane, system, detail["entrypoint"], "primary")
    elif remote:
        extension = ticket.get("extension")
        if extension not in {"." + fmt for fmt in remote_formats}:
            raise ValueError("Formato Cloud inválido")
        content = lane / ("content" + extension)
        verify_bound(content, ticket["bytes"], ticket["identity"])
    else:
        content = lane / "content.gba"
        verify_content(content, ticket["bytes"], ticket["sha256"])
    plan = json.loads((root / "engines.json").read_bytes())
    if plan["platform"] != "Amlogic-ng.arm":
        raise ValueError("GamingCloud de laboratorio requiere NG")
    abi, records = ABI[plan["platform"]], plan["sha256"]
    binary = artifacts(root, records, "bin/retroarch", abi)
    engine = (detail["engine"] if direct else
              direct_engine(system, extended) if remote and extended is not None else GATED[system])
    core = artifacts(root, records, "cores/" + LIBRETRO[engine][0] + "_libretro.so", abi)
    conf = artifacts(root, records, "config/pcsx.cfg" if engine == "pcsx" else "config/nes.cfg")
    home = state_directory(os.environ["MASQELEC_DATA"])
    key = hashlib.sha256(f'{ticket["library"]}:{system}:{ticket["game"]}'.encode()).hexdigest()
    workspace = private_workspace(home, key)
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(15)
        peer.connect(str(lane / "attachment"))
        peer.sendall(b"V")
        if peer.recv(1) != b"R":
            raise PermissionError("Cloud no acreditó la unidad de juego")
    environment = {**os.environ, "HOME": str(workspace), "XDG_DATA_HOME": str(workspace),
                   "XDG_CONFIG_HOME": str(workspace), "LD_LIBRARY_PATH": str(root / "lib")}
    if direct and "cache_digest" in ticket:
        print(f"R20 ENGINE_LAUNCH reservation={ticket['reservation']} monotonic={time.monotonic():.3f}", flush=True)
    return retroarch([str(binary), "--config", str(conf), "-L", str(core)], content,
                     workspace, home, environment, engine, {}, subprocess.run,
                     library=None if direct else home, asset_root=root, asset_records=records,
                     approved_bios=approved_bios, video_selection=(system, key))


if __name__ == "__main__":
    try:
        sys.exit(launch(Path(__file__).absolute().parents[1]))
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print(f"EmuELEC GamingCloud: {error}", flush=True)
        sys.exit(2)
