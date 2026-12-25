"""R20 negotiated backing: local immutable objects owned and pinned by Cloud.

The signed editorial declaration and its RC17 digest remain unchanged. No
directory is exposed to the game, and no bytes are copied by this consumer.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import time

from direct_content import ARCADE, MAX_FILES, MAX_SIZE, valid_hash, validate_offer
from gaming_v1 import ProtocolError
from path_trust import LOCAL_FILESYSTEMS, TrustedTree, descriptor_mount, read_mounts
from remote_content import snapshot

EXTENSION = "arcade-cache/1"
CACHE_ROOT = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/gaming-arcade-cache-v1/objects")
LIMITS = {"prepare_timeout_seconds": 900, "prepare_stall_seconds": 120,
          "status_poll_ms": 1000, "prepared_seconds": 120}
PHASES = {"VALIDATING", "CHECKING_CACHE", "FETCHING", "VERIFYING", "COMMITTING"}
IDENTITY_FIELDS = ("device", "inode", "mtime_ns", "ctime_ns")
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,19})")


def decimal(value):
    return isinstance(value, str) and DECIMAL.fullmatch(value) is not None and int(value) < 2**64


def eligible(system, item):
    return (system in ARCADE and item.get("kind") in {"primary", "parent", "arcade_bios"}
            and item.get("strategy") == "REMOTE_READ"
            and PurePosixPath(item["path"]).suffix.lower() == ".zip")


def backing_identity(backing, length):
    identity = backing["identity"]
    return [int(identity["device"]), int(identity["inode"]), length,
            int(identity["mtime_ns"]), int(identity["ctime_ns"])]


def validate_backing(backing):
    if (not isinstance(backing, dict) or set(backing) != {
            "type", "source", "sha256", "mount_id", "identity"}
            or backing["type"] != "LOCAL_CACHE" or not valid_hash(backing["sha256"])
            or backing["source"] != str(CACHE_ROOT / backing["sha256"])
            or not decimal(backing["mount_id"]) or int(backing["mount_id"]) == 0
            or not isinstance(backing["identity"], dict)
            or set(backing["identity"]) != set(IDENTITY_FIELDS)
            or any(not decimal(backing["identity"][field]) for field in IDENTITY_FIELDS)):
        raise ProtocolError("Objeto de caché arcade no acreditado")


def cache_digest(boot, session, reservation, content_digest, files):
    body = [boot, session, reservation, content_digest,
            [{"path": item["path"], "backing": item["backing"]}
             for item in files if "backing" in item]]
    return hashlib.sha256((json.dumps(body, sort_keys=True, ensure_ascii=False,
                          allow_nan=False, separators=(",", ":")) + "\n").encode()).hexdigest()


def validate_cached_offer(offer, *, boot, session, reservation, digest, system,
                          fmt, romset, prepared_bytes, content_digest, limits=None):
    if not valid_hash(digest) or not isinstance(offer.get("files"), list):
        raise ProtocolError("Falta cache_digest de la reserva arcade")
    original, by_path = [], {}
    for item in offer["files"]:
        if not isinstance(item, dict):
            raise ProtocolError("Recurso de caché arcade inválido")
        bare = {k: v for k, v in item.items() if k != "backing"}
        original.append(bare)
        if "backing" in item:
            validate_backing(item["backing"])
            # The existing validator rejects invalid and duplicate logical paths.
            if not isinstance(item.get("path"), str):
                raise ProtocolError("Ruta de caché arcade inválida")
            by_path[item["path"]] = item["backing"]
    detail = validate_offer({**offer, "files": original}, system=system, fmt=fmt,
                            romset=romset, prepared_bytes=prepared_bytes,
                            content_digest=content_digest, limits=limits)
    paths = {i["path"] for i in detail["files"] if eligible(system, i)}
    if not paths or paths != set(by_path):
        raise ProtocolError("Conjunto de ZIP arcade incompleto o no autorizado")
    files = tuple({**item, **({"backing": by_path[item["path"]]} if item["path"] in by_path else {})}
                  for item in detail["files"])
    if cache_digest(boot, session, reservation, content_digest, files) != digest:
        raise ProtocolError("Digest de caché arcade no coincide con la reserva")
    return {**detail, "files": files, "cache_digest": digest}


def validate_progress(progress):
    if not isinstance(progress, dict) or set(progress) != {
            "phase", "files_total", "files_ready", "bytes_total", "bytes_ready", "bytes_inflight"}:
        raise ProtocolError("Progreso de preparación arcade inválido")
    if progress["phase"] not in PHASES:
        raise ProtocolError("Fase de preparación arcade inválida")
    for key, maximum in (("files_total", MAX_FILES), ("files_ready", MAX_FILES),
                         ("bytes_total", MAX_SIZE * MAX_FILES), ("bytes_ready", MAX_SIZE * MAX_FILES),
                         ("bytes_inflight", MAX_SIZE)):
        value = progress[key]
        if value is None and key in {"files_total", "bytes_total"}:
            continue
        if type(value) is not int or not 0 <= value <= maximum:
            raise ProtocolError("Contador de preparación arcade inválido")
    files, size = progress["files_total"], progress["bytes_total"]
    if ((files is None) != (size is None)
            or files is None and any(progress[k] for k in ("files_ready", "bytes_ready", "bytes_inflight"))
            or files is not None and (not files or not size or progress["files_ready"] > files
                                      or progress["bytes_ready"] + progress["bytes_inflight"] > size)):
        raise ProtocolError("Totales de preparación arcade inconsistentes")
    return dict(progress)


def _identity(fd, item):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
            or stat.S_IMODE(info.st_mode) != 0o444
            or snapshot(fd) != backing_identity(item["backing"], item["bytes"])):
        raise PermissionError("Objeto arcade local cambió o no es inmutable")


@contextmanager
def open_cached(item, *, check=lambda: None):
    """Open and hash the exact inode before systemd starts its attachment timer."""
    backing = item["backing"]
    validate_backing(backing)
    name = backing["sha256"]
    tree = TrustedTree(CACHE_ROOT, (name,))
    with tree.open() as (directory, proof):
        for parent in (CACHE_ROOT, CACHE_ROOT.parent):
            if stat.S_IMODE(proof[parent][2]) != 0o700 or proof[parent][3] != 0:
                raise PermissionError("Directorio privado arcade no acreditado")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        try:
            mount = proof[CACHE_ROOT][0]
            if (mount.fs not in LOCAL_FILESYSTEMS or descriptor_mount(fd) != mount.mount_id
                    or mount.mount_id != int(backing["mount_id"])):
                raise PermissionError("Montaje de caché arcade cambiado")
            _identity(fd, item)
            sha = hashlib.sha256()
            remaining = item["bytes"]
            check()
            next_check = time.monotonic() + 1
            while remaining:
                if time.monotonic() >= next_check:
                    check()
                    next_check = time.monotonic() + 1
                data = os.read(fd, min(1024 * 1024, remaining))
                if not data:
                    raise PermissionError("Objeto arcade local truncado")
                sha.update(data)
                remaining -= len(data)
            if os.read(fd, 1) or sha.hexdigest() != name:
                raise PermissionError("SHA256 de caché arcade inválido")
            _identity(fd, item)
            check()
            yield fd
        finally:
            os.close(fd)


def verify_cached_bound(path, item):
    """Verify the same inode and an individual RO bind, not the source mount ID."""
    validate_backing(item["backing"])
    rows = [m for m in read_mounts() if m.target == path]
    if len(rows) != 1 or rows[0].fs not in LOCAL_FILESYSTEMS or not rows[0].readonly:
        raise PermissionError("Bind de caché arcade no acreditado")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if (descriptor_mount(fd) != rows[0].mount_id
                or not os.fstatvfs(fd).f_flag & os.ST_RDONLY):
            raise PermissionError("Bind de caché arcade no es de solo lectura")
        _identity(fd, item)
    finally:
        os.close(fd)
