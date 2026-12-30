"""E3-A: source-independent native presentation, not launch authority.

Only a root-issued native-selection credential or an authenticated G2
sidecar can establish a native identity. No title/path matching.
"""
from dataclasses import replace
import hashlib

from native_registry import native_identity


def navigation_game(library, port, variant):
    return "gc-" + hashlib.sha256(
        (library + "\0" + port + "\0" + variant).encode()).hexdigest()[:32]


def bind_catalog(navigation, catalog):
    """Match the signed sidecar to the exact navigation row; never admit play."""
    if catalog is None:
        return None
    if (catalog.generation != navigation.generation
            or (catalog.plan is not None and catalog.plan.library != navigation.library)):
        raise ValueError("Native navigation generation mismatch")
    game = navigation_game(navigation.library, catalog.port_id, catalog.variant)
    row = navigation.games.get(game, {})
    if (row.get("platform"), row.get("format"), row.get("resource_revision"),
            row.get("availability")) != ("ports", "native", catalog.revision, "UNVERIFIED"):
        raise ValueError("Native navigation row mismatch")
    # Unknown but authenticated ports remain metadata only. They are never
    # conflated with a registered local installation.
    return game, (catalog.port_id, catalog.variant) if catalog.plan is not None else None


def native_cloud_key(library, system, game, row):
    """Validate metadata-only identity emitted by the trusted projection."""
    proof = row.get("native_identity")
    if proof is None:
        return None
    if (system != "ports" or not isinstance(proof, list) or len(proof) != 2
            or not all(isinstance(part, str) for part in proof)
            or game != navigation_game(library, *proof)
            or row.get("strategy") not in (None, "REMOTE_READ")):
        raise ValueError("Invalid native presentation identity")
    return native_identity(*proof)


def local_entry(entry, port, variant, source=None):
    """Keep the original broker and save token separate from the UI key."""
    expected = ("native-usb:" + source + ":" if source else "native-local:") + port + ":" + variant
    if (entry.strategy != ("NATIVE_USB" if source else "NATIVE_LOCAL")
            or entry.source != "native-local" or entry.system != "ports"
            or entry.key != expected or not entry.available):
        raise ValueError("Expected admitted native entry")
    return replace(entry, key=native_identity(port, variant), launch_key=entry.key,
                   native_owner=source or "")


def unify(entries):
    """One native row, USB > LOCAL > Cloud; others unchanged.

    Duplicate equal-rank candidates are ambiguous, not arbitrary disk choice.
    The local candidate is already admitted and carries the old broker key.
    """
    from library import ART_FIELDS, TEXT_FIELDS
    selected = {}
    ordinary = []
    ranks = {"NATIVE_USB": 3, "NATIVE_LOCAL": 2, "CLOUD_RESOURCE_UNVERIFIED": 1, "REMOTE_READ": 1}
    for entry in entries:
        if not entry.key.startswith("np-"):
            ordinary.append(entry)
            continue
        if entry.system != "ports" or entry.strategy not in ranks:
            raise ValueError("Invalid native library candidate")
        if entry.source == "cloud" and (entry.available != (entry.strategy == "REMOTE_READ") or entry.launch_key):
            raise ValueError("Native Cloud admission inconsistent")
        selected.setdefault(entry.key, []).append(entry)
    for candidates in selected.values():
        candidates.sort(key=lambda row: ranks[row.strategy], reverse=True)
        if len(candidates) > 1 and ranks[candidates[0].strategy] == ranks[candidates[1].strategy]:
            raise ValueError("Ambiguous native library candidate")
        winner = candidates[0]
        if winner.source != "cloud":
            remote = next((row for row in candidates if row.source == "cloud"), None)
            if remote is not None:
                fields = {k: v for k, v in remote.metadata if k in TEXT_FIELDS or k in ART_FIELDS}
                fields.update(winner.metadata)
                winner = replace(winner, title=remote.title, metadata=tuple(fields.items()))
        ordinary.append(winner)
    return tuple(ordinary)


def legacy_token(entry):
    return hashlib.sha256(entry.launch_key.encode()).hexdigest() if entry.launch_key else None


def personal_entry(entry):
    return entry.source == "cloud" or entry.key.startswith("np-")


def external_personal(credential, owner, port, variant):
    """Explicit external owner; reuse the accredited archive, never internal fallback.

    Only a trusted caller can select the owner. Missing/unwritable owners
    block future Cloud launch. Content transport plays no role in this key.
    """
    from usb_persistence import Personal
    from storage import IDENTITY
    native_identity(port, variant)
    if (not isinstance(owner, str) or not owner.startswith("usb-")
            or not IDENTITY.fullmatch(owner) or owner not in credential.get("writable", {})):
        raise PermissionError("Native external state owner unavailable")
    key = "native-usb:" + owner + ":" + port + ":" + variant
    return Personal(credential, owner, "ports", hashlib.sha256(key.encode()).hexdigest())
