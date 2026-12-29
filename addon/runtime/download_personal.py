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
