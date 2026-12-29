# SPDX-License-Identifier: GPL-2.0-or-later
"""Verified identity and conservative save fallback for offline installations.

The trusted host must supply an authenticated manifest, a pinned admitted
source and the selected local entry. USB receipts, names, catalog tokens and
mtime alone never establish an alias. No write to a secondary origin.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import PurePosixPath
import stat
import secrets

from download_install import _directory, _open_regular, _rename_noreplace, CHUNK
from download_protocol import authenticate, pinned_key, sha
from library import Entry, references
from storage import Source
from path_trust import descriptor_mount

MAX_SRAM = 32 * 1024 * 1024
SRAM_NAMES = ("game.srm", "content.srm")


@dataclass(frozen=True)
class Alias:
    remote_key: str
    local_key: str
    revision: str
    manifest_digest: str


def prove(manifest, entry, source, root_fd, *, revalidate, key_reader=pinned_key,
          checkpoint=lambda: None):
    """Match the selected manual/installed ROM and its exact dependency bytes.

    For a single file its basename may differ. For a CUE closure, its relative
    track layout must match. Only selected content is hashed; never scan all
    ROMs or use an untrusted USB receipt as an identity proof.
    """
    plan = manifest.plan
    verified = authenticate(manifest.raw, library=plan.library, game=plan.game,
                            revision=plan.revision, system=plan.system,
                            manifest_digest=sha(manifest.raw), key_reader=key_reader)
    if verified != manifest:
        raise ValueError("Manifest binding changed")
    if (not isinstance(entry, Entry) or not isinstance(source, Source)
            or entry.source != source.identity or entry.source == "cloud"
            or entry.system != plan.system or not entry.available
            or not entry.path.is_relative_to(source.system_directory(entry.system))
            or not entry.path.is_relative_to(source.roms)):
        raise ValueError("Local alias not admitted")
    root = source.volume if source.volume is not None else source.roms
    mount = descriptor_mount(root_fd)
    if not root.is_absolute() or ".." in root.parts or (source.mount_id and source.mount_id != mount):
        raise PermissionError("Alias mount changed")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    # Reopen the absolute root without following any component.
    fd = os.open("/", flags)
    try:
        for part in root.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        if descriptor_mount(fd) != mount or not os.path.samestat(os.fstat(fd), os.fstat(root_fd)):
            raise PermissionError("Alias source changed")
    finally:
        os.close(fd)

    def guard():
        checkpoint()
        if revalidate() is not True:
            raise PermissionError("Alias source no longer admitted")

    guard()
    actual = set(references(source, entry.path))
    expected = {}
    primary = PurePosixPath(plan.entrypoint)
    if entry.path.suffix.lower() != primary.suffix.lower():
        raise ValueError("Alias content format differs")
    for resource in plan.files:
        relative = PurePosixPath(resource.path)
        if relative == primary:
            path = entry.path
        else:
            # No traversal to another directory outside selected content.
            try:
                path = entry.path.parent / relative.relative_to(primary.parent)
            except ValueError as error:
                raise ValueError("Alias dependency layout unsupported") from error
        expected[path] = resource
    if len(expected) != len(plan.files) or set(expected) != actual:
        raise ValueError("Alias dependency closure differs")
    for path, resource in expected.items():
        guard()
        parts = path.relative_to(root).parts
        with _directory(root_fd, mount, parts[:-1]) as parent:
            fd = _open_regular(parent, mount, parts[-1])
            with os.fdopen(fd, "rb") as stream:
                before = os.fstat(fd)
                if before.st_size != resource.size:
                    raise ValueError("Alias resource size differs")
                digest = hashlib.sha256()
                remaining = resource.size
                while remaining:
                    guard()
                    block = stream.read(min(CHUNK, remaining))
                    if not block:
                        raise ValueError("Alias resource truncated")
                    digest.update(block)
                    remaining -= len(block)
                after = os.fstat(fd)
                if (stream.read(1) or digest.hexdigest() != resource.sha256
                        or (before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                        != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                    raise ValueError("Alias resource bytes differ")
                current = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
                if not os.path.samestat(after, current) or current.st_ctime_ns != after.st_ctime_ns:
                    raise ValueError("Alias resource replaced")
    guard()
    return Alias(f"{plan.library}:{plan.system}:{plan.game}", entry.key,
                 plan.revision, plan.manifest_sha256)


@dataclass(frozen=True)
class Save:
    key: str
    engine: str
    data: bytes


def choose_sram(alias, primary, alternatives, *, engine, selected_key):
    """Primary is authoritative; fallback only if one unambiguous SRAM exists.

    The caller obtains snapshots from admitted storage (USB broker or private
    workspace), not from frontend paths. Conflicts never use wall-clock time.
    No savestates, configs, remaps or screenshots migrate implicitly.
    """
    if not isinstance(alias, Alias) or selected_key not in (alias.local_key, alias.remote_key):
        raise ValueError("Unverified save identity")
    allowed = {alias.local_key, alias.remote_key}

    def valid(save):
        if (not isinstance(save, Save) or save.key not in allowed or save.engine != engine
                or type(save.data) is not bytes or not 0 < len(save.data) <= MAX_SRAM):
            raise ValueError("Unsupported or incompatible save snapshot")
        return save.data

    if primary is not None:
        if primary.key != selected_key:
            raise ValueError("Wrong primary save origin")
        return "PRIMARY", valid(primary)
    candidates = tuple(alternatives)
    if any(save.key == selected_key for save in candidates):
        raise ValueError("Fallback must come from another origin")
    unique = {valid(save) for save in candidates}
    if len(unique) > 1:
        return "CONFLICT", None
    if not unique:
        return "EMPTY", None
    return "FALLBACK", unique.pop()


def _workspace(fd):
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Untrusted private save workspace")
    return descriptor_mount(fd)


def read_sram(workspace_fd, *, key, engine):
    """Read only the existing SRAM names from a private workspace.

    A USB snapshot is first restored through the existing broker into a fresh
    private directory by the caller. Two differing legacy/current files are
    an explicit conflict, not a timestamp-based decision.
    """
    mount = _workspace(workspace_fd)
    candidates = set()
    for name in SRAM_NAMES:
        try:
            fd = _open_regular(workspace_fd, mount, name)
        except FileNotFoundError:
            continue
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(fd)
            if not 0 < before.st_size <= MAX_SRAM or before.st_uid != os.getuid() or before.st_mode & 0o077:
                raise ValueError("Invalid SRAM snapshot")
            data = stream.read(MAX_SRAM + 1)
            after = os.fstat(fd)
            current = os.stat(name, dir_fd=workspace_fd, follow_symlinks=False)
            if (len(data) != before.st_size
                    or not os.path.samestat(after, current)
                    or (before.st_mtime_ns, before.st_ctime_ns) != (after.st_mtime_ns, after.st_ctime_ns)
                    or current.st_ctime_ns != after.st_ctime_ns):
                raise ValueError("SRAM snapshot changed")
            candidates.add(data)
    if len(candidates) > 1:
        raise ValueError("Conflicting SRAM names in selected origin")
    return Save(key, engine, candidates.pop()) if candidates else None


def seed_sram(workspace_fd, *, data, staged_gba=False):
    """Seed only a missing primary in the already private launch workspace.

    Never overwrite either canonical or legacy GBA filename. The caller must
    persist solely through the selected origin's existing save mechanism.
    The existing session owner excludes any concurrent engine or save writer.
    """
    _workspace(workspace_fd)
    if type(data) is not bytes or not 0 < len(data) <= MAX_SRAM:
        raise ValueError("Invalid fallback SRAM")

    def absent():
        for name in SRAM_NAMES:
            try:
                os.stat(name, dir_fd=workspace_fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            raise FileExistsError("Primary SRAM already exists")

    absent()
    name = "content.srm" if staged_gba else "game.srm"
    temp = ".sram-seed-" + secrets.token_hex(16)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=workspace_fd)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        absent()
        _rename_noreplace(workspace_fd, temp, workspace_fd, name)
        os.fsync(workspace_fd)
    finally:
        try:
            os.unlink(temp, dir_fd=workspace_fd)
        except FileNotFoundError:
            pass

# Initially only cartridge SRAM with a known libretro engine. Disc memory
# cards, N64, native ports and savestates need separate format qualification.
SHARED_ENGINES = {
    "nes": "fceumm", "snes": "snes9x", "gb": "gambatte", "gbc": "gambatte",
    "megadrive": "genesis-plus-gx", "mastersystem": "genesis-plus-gx",
    "gamegear": "genesis-plus-gx", "gba": "mgba",
}
MAX_ALIASES = 8
MAX_ALIAS_ROM = 64 * 1024 * 1024
ENGINE_RECEIPT = "r29-sram-engine.json"


def token_for_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


def verified_pairs(owner, navigation, mixed, games, volumes, token):
    """Root-only proof at the existing launch barrier, no network/USB writes.

    A completed private job is only a candidate index. Authenticate its
    durable envelope and hash the exact ordinary USB entry on its live
    admitted mount. Never trust a receipt on the USB or a name match.
    """
    import json
    import time
    from download_host import Destination
    from download_transfer import Transfer
    from direct_content import SINGLE, engine as direct_engine

    # Avoid legacy resolve paths that can remap the chosen game ID.
    if (mixed is None or not mixed.remote or not getattr(mixed.client, "direct_prepare", False)
            or mixed.pinned.library != navigation.library
            or mixed.pinned.generation != navigation.generation
            or mixed.client.clock() >= mixed.pinned.expires_at):
        return []
    selected = games.get(token)
    candidates = []
    deadline = time.monotonic() + 15
    with owner.lock:
        if owner.admission.phase != "GAME" or not owner.adapter.quiet():
            raise PermissionError("Save proof requires a joined writer")
        for job in owner.queue.snapshot():
            if job.phase != "COMPLETE" or job.library != navigation.library:
                continue
            row = navigation.games.get(job.game, {})
            system = row.get("platform")
            engine = SHARED_ENGINES.get(system)
            cloud = token_for_key(f"{job.library}:{system}:{job.game}")
            if (engine is None or row.get("format") not in SINGLE[system][1]
                    or row.get("resource_revision") != job.revision
                    or cloud not in mixed.tokens or job.total > MAX_ALIAS_ROM):
                continue
            signed = mixed.pinned.platforms.get(system, {}).get(job.game, {})
            if (signed.get("format") != row.get("format") or
                    direct_engine(system, row["format"], signed.get("romset"),
                                  content_set=signed.get("content_set") is True) != engine):
                continue
            identity = "usb-" + job.usb_uuid
            if identity not in volumes:
                continue
            if selected is not None and (selected.source != identity or selected.system != system):
                continue
            if selected is None and token != cloud:
                continue
            source, _ = volumes[identity]
            directory = "gc-" + token_for_key(json.dumps(
                [job.library, system, job.game], separators=(",", ":")))
            parent = source.system_directory(system) / directory
            if selected is not None and not selected.path.is_relative_to(parent):
                continue
            candidates.append((job, source, parent, cloud, system, engine))
        if len(candidates) > MAX_ALIASES:
            raise ValueError("Too many save aliases")
        result = []
        for job, source, parent, cloud, system, engine in candidates:
            def checkpoint():
                if time.monotonic() >= deadline:
                    raise TimeoutError("Save identity proof deadline")
            checkpoint()
            transfer = Transfer(owner.adapter.client, job, owner.adapter.store.wire_access(job),
                                key_reader=owner.adapter.key_reader)
            manifest = transfer.manifest
            plan = manifest.plan
            if (plan.system != system or len(plan.files) != 1
                    or plan.directory != parent.name or
                    plan.entrypoint.rsplit(".", 1)[-1].lower() != navigation.games[job.game]["format"]):
                raise ValueError("Save manifest and catalog differ")
            path = parent / plan.entrypoint
            local = token_for_key(f"{source.identity}:{path.relative_to(source.roms).as_posix()}")
            if token not in (local, cloud):
                continue
            entry = games.get(local)
            if entry is None or entry.path != path or entry.readonly:
                raise ValueError("Downloaded save source unavailable")
            destination = Destination(owner.adapter.observe, job.usb_uuid)
            try:
                alias = prove(manifest, entry, source, destination.fd,
                              revalidate=lambda: (owner.adapter.permitted_volume(job.usb_uuid) is True
                                                  and destination.inspect()),
                              key_reader=owner.adapter.key_reader, checkpoint=checkpoint)
            finally:
                destination.close()
            if token_for_key(alias.remote_key) != cloud or token_for_key(alias.local_key) != local:
                raise ValueError("Save alias identity changed")
            pair = dict(cloud=cloud, usb=local, source=source.identity, system=system, engine=engine)
            if pair not in result:
                result.append(pair)
        return result


def shared_pairs(credential, token):
    import socket
    import re
    from usb_persistence import frame
    from storage import IDENTITY
    if credential is None or credential.get("download_pilot") is not True:
        return []
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(25)
        connection.connect(credential["socket"])
        with connection.makefile("rwb") as stream:
            frame(stream, dict(op="r29-save-aliases", secret=credential["secret"], token=token))
            reply = frame(stream)
    pairs = reply.get("pairs")
    if not isinstance(pairs, list) or len(pairs) > MAX_ALIASES:
        raise ValueError("Save alias proof unavailable")
    for pair in pairs:
        if (not isinstance(pair, dict) or set(pair) != {"cloud", "usb", "source", "system", "engine"}
                or any(not isinstance(pair[k], str) for k in pair)
                or not all(re.fullmatch(r"[a-f0-9]{64}", pair[k]) for k in ("cloud", "usb"))
                or pair["cloud"] == pair["usb"] or token not in (pair["cloud"], pair["usb"])
                or not pair["source"].startswith("usb-") or not IDENTITY.fullmatch(pair["source"])
                or pair["engine"] != SHARED_ENGINES.get(pair["system"])):
            raise ValueError("Invalid save alias proof")
    return pairs


def _read_workspace(workspace, home, key, engine):
    from profiles import directory
    try:
        directory(workspace, home)
    except FileNotFoundError:
        return None
    fd = os.open(workspace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        return read_sram(fd, key=key, engine=engine)
    finally:
        os.close(fd)


def stamp_usb_engine(workspace, engine):
    """Provenance for GBA, which can run either mGBA or gpSP."""
    import json
    from editorial import durable_replace
    save = _read_workspace(workspace, workspace, "", engine)
    if save is not None:
        durable_replace(workspace / ENGINE_RECEIPT, json.dumps(
            dict(engine=engine, sha256=hashlib.sha256(save.data).hexdigest())).encode())


def seed_from_origin(workspace, home, token, engine, credential, *, staged_gba=False):
    """Copy an unambiguous missing SRAM, never touch a non-selected origin."""
    from tempfile import TemporaryDirectory
    from profiles import directory, read_profile
    from pathlib import Path
    from usb_persistence import Personal
    try:
        directory(workspace, workspace)
        # Primary wins even if malformed. No fallback on a read error.
        if any(os.path.lexists(workspace / name) for name in SRAM_NAMES):
            return "PRIMARY"
        pairs = shared_pairs(credential, token)
        candidate = None
        for pair in pairs:
            if pair["engine"] != engine:
                continue
            if token == pair["usb"]:
                remote = home / "personal" / pair["cloud"]
                # Historical Cloud GBA uses only mGBA. Other eligible systems
                # also have a single engine in the Cloud launch policy.
                save = _read_workspace(remote, home, pair["cloud"], engine)
            else:
                # Restore only SRAM/provenance, never another origin's states
                # or settings. Scratch lives on internal disk, not runtime RAM.
                with TemporaryDirectory(dir=home, prefix=".r29-sram-") as scratch:
                    secondary = Path(scratch)
                    Personal(credential, pair["source"], pair["system"], pair["usb"]).load_sram(secondary)
                    save = _read_workspace(secondary, secondary, pair["usb"], engine)
                    if save is not None and pair["system"] == "gba":
                        # Old GBA USB archives may be gpSP; do not guess.
                        try:
                            receipt = read_profile(secondary / ENGINE_RECEIPT, secondary)
                        except FileNotFoundError:
                            return "UNVERIFIED_ENGINE"
                        if receipt != dict(engine=engine, sha256=hashlib.sha256(save.data).hexdigest()):
                            return "UNVERIFIED_ENGINE"
            if save is not None:
                if candidate is not None and candidate != save.data:
                    return "CONFLICT"
                candidate = save.data
        if candidate is None:
            return "EMPTY"
        fd = os.open(workspace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            seed_sram(fd, data=candidate, staged_gba=staged_gba)
        finally:
            os.close(fd)
        return "FALLBACK"
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        # A failed optional lookup must never overwrite or prevent ordinary
        # launch with the primary save. Do not report a successful migration.
        return "UNAVAILABLE"
