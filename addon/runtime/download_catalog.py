# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a narrow catalog delta from a verified ordinary USB installation.

No live frontend mutation; the trusted host must authenticate the current
Cloud revision before replacing its remote row and coordinate ES refresh.
The manual USB key survives, including the existing portable save namespace.
"""
from dataclasses import dataclass, replace
import os

from download_recovery import Recovery
from library import Entry, references, SUPPORTED, TEXT_FIELDS, ART_FIELDS
from path_trust import descriptor_mount
from storage import Source


@dataclass(frozen=True)
class Installed:
    entry: Entry
    remote_key: str
    revision: str


def inspect(recovery, source, volume_fd, *, revalidate, folder="roms",
            common_layout=True, checkpoint=lambda: None):
    """Prove a committed installation and derive the ordinary USB catalog key.

    source is the freshly resolved USB library, not the pre-download snapshot
    (an empty USB may have acquired its first ROM directory during publication).
    No full USB library scan is needed. The caller also checks device generation.
    """
    if (not isinstance(recovery, Recovery) or not isinstance(source, Source)
            or source.identity != "usb-" + recovery.usb_uuid or source.volume is None
            or source.mount_id != descriptor_mount(volume_fd)):
        raise PermissionError("Installed catalog source not admitted")
    current = os.open(source.volume, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        actual, expected = os.fstat(current), os.fstat(volume_fd)
        if (descriptor_mount(current) != source.mount_id
                or (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino)):
            raise PermissionError("Installed catalog volume changed")
    finally:
        os.close(current)
    entrypoint = recovery.reconcile_publication(
        volume_fd, source.mount_id, usb_uuid=recovery.usb_uuid, revalidate=revalidate,
        folder=folder, common_layout=common_layout, checkpoint=checkpoint)
    if entrypoint is None:
        raise ValueError("Installation not published")
    plan = recovery.plan
    path = source.volume / entrypoint
    parent = source.system_directory(plan.system)
    if (not path.is_relative_to(parent / plan.directory)
            or not path.is_relative_to(source.roms)
            or path.suffix.lower() not in SUPPORTED.get(plan.system, ())):
        raise ValueError("Installed content not visible to ordinary USB library")
    # Use exactly the manual library's resource closure; never expose a private
    # descriptor or a different executable strategy as a downloaded game.
    members = references(source, path)
    expected = {parent / plan.directory / f.path for f in plan.files}
    if set(members) != expected or revalidate() is not True:
        raise ValueError("Installed content differs from manual library")
    relative = path.relative_to(source.roms).as_posix()
    return Installed(Entry(f"{source.identity}:{relative}", plan.system, path.stem,
                           source.identity, path, "LOCAL", True, readonly=source.readonly),
                     f"{plan.library}:{plan.system}:{plan.game}", plan.revision)


def merge(entries, installation, *, authenticated_revision=None):
    """Return (new snapshot, focus alias) without touching personal storage.

    Only an independently authenticated revision of the *current* Cloud row
    can suppress that exact remote row. Old/unknown revisions and other USB
    copies remain separate. Existing local metadata remains authoritative;
    editorial fields may be displayed from the matching remote row. The UI
    can move focus via the alias; migration of Cloud personal data is separate.
    """
    if not isinstance(installation, Installed):
        raise ValueError("Expected verified installation")
    local = installation.entry
    rows = tuple(entries)
    if len({entry.key for entry in rows}) != len(rows):
        raise ValueError("Ambiguous catalog snapshot")
    old = next((entry for entry in rows if entry.key == local.key), None)
    if old is not None:
        if (old.source, old.path, old.system) != (local.source, local.path, local.system):
            raise ValueError("Catalog key collision")
        local = replace(local, title=old.title, metadata=old.metadata)
    remote = next((entry for entry in rows if entry.key == installation.remote_key
                   and entry.source == "cloud" and entry.system == local.system), None)
    matching = remote is not None and authenticated_revision == installation.revision
    if matching:
        editorial = {key: value for key, value in remote.metadata
                     if key in TEXT_FIELDS or key in ART_FIELDS}
        editorial.update(dict(local.metadata))
        local = replace(local, title=remote.title if old is None else local.title,
                        metadata=tuple(editorial.items()))
    result = []
    inserted = False
    for entry in rows:
        if entry.key == local.key or matching and entry.key == remote.key:
            if not inserted:
                result.append(local)
                inserted = True
        else:
            result.append(entry)
    if not inserted:
        result.append(local)
    return tuple(result), ({remote.key: local.key} if matching else {})


def prefer_local(entries, aliases, key_for):
    """Only trusted host-proven pairs; retain USB key and Cloud editorial data."""
    result = tuple(entries)
    by_token = {key_for(row): row for row in result}
    for remote, local in aliases:
        cloud, usb = by_token.get(remote), by_token.get(local)
        if (cloud is None or usb is None or cloud.source != "cloud"
                or not usb.source.startswith("usb-") or cloud.system != usb.system):
            continue
        result, _ = merge(result, Installed(usb, cloud.key, "verified"),
                          authenticated_revision="verified")
        result = tuple(replace(row, title=cloud.title) if row.key == usb.key else row
                       for row in result)
    return result


def persist_titles(entries, aliases, sources, credential, key_for):
    """Persist just the verified game's editorial title on its external disk.

    Existing broker/Gamelist compare-and-swap is used; no media cache path,
    personal data, unverified metadata or other game's fields are written.
    """
    from usb_gamelist import update
    from usb_persistence import Personal
    by_key = {key_for(row): row for row in entries}
    writable = {source.identity: source for source in sources if not source.readonly}
    for remote, local in aliases:
        cloud, usb = by_key.get(remote), by_key.get(local)
        if (cloud is None or usb is None or cloud.source != "cloud"
                or usb.source not in writable or cloud.system != usb.system
                or cloud.title == usb.title or not 0 < len(cloud.title) <= 1024):
            continue
        try:
            directory = writable[usb.source].system_directory(usb.system)
            content, previous = update([(usb, {"name": cloud.title})], directory)
            Personal(credential, usb.source, usb.system, local).gamelist(content, previous)
        except (OSError, ValueError, RuntimeError):
            print("R29 USB_EDITORIAL_TITLE=PENDING", flush=True)


def refresh(entries, installation, run_dir, home, *, authenticated_revision,
            frontend_stopped, commit_personal, still_admitted):
    """Refresh just the affected system at an existing renderer-safe boundary.

    The caller owns the session and excludes concurrent ES restart. Never
    overwrite ES edits while it is active; use its existing commit path first.
    No IPC to the native frontend or new service is introduced here.
    """
    from dispatcher import projection
    import hashlib

    rows = tuple(entries)
    if frontend_stopped() is not True or still_admitted() is not True:
        raise PermissionError("Catalog refresh not admitted")
    # Validate selection before asking ES to commit. Then obtain a freshly
    # reconciled snapshot from the same commit callback.
    merge(rows, installation, authenticated_revision=authenticated_revision)
    refreshed = commit_personal()
    if not isinstance(refreshed, tuple) or not all(isinstance(row, Entry) for row in refreshed):
        raise RuntimeError("Personal metadata commit not acknowledged")
    if {r.key for r in refreshed} != {r.key for r in rows}:
        raise RuntimeError("Catalog changed during metadata commit")
    # Preserve all unrelated systems exactly; their projected XML is untouched.
    old = {r.key: r for r in rows}
    if any((r.source, r.system, r.path) != (old[r.key].source, old[r.key].system, old[r.key].path)
           for r in refreshed):
        raise RuntimeError("Catalog identity changed during metadata commit")
    updated, aliases = merge(refreshed, installation, authenticated_revision=authenticated_revision)
    if frontend_stopped() is not True or still_admitted() is not True:
        raise PermissionError("Catalog refresh admission changed")
    # The commit can have updated native gamelists. The caller must pass a
    # freshly reconciled snapshot for local metadata, not obsolete snapshots.
    projection(updated, run_dir, home, only={installation.entry.system})
    return updated, {hashlib.sha256(old.encode()).hexdigest():
                     hashlib.sha256(new.encode()).hexdigest()
                     for old, new in aliases.items()}
