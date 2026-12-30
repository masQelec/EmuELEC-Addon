# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only G2 native sidecar verification; *not* launch/download admission.

The G2 wire body is an authenticated inventory, not a capability granting
execution. Engines, data roots, markers and target ABIs are locally chosen.
Unknown ports remain metadata only. No Cloud path is opened by this module.
"""
from base64 import b64decode, b64encode
from dataclasses import dataclass
import hashlib
import re
import unicodedata

from cloud_signature import pinned_key, _verify
from download_plan import (NativePlan, NativeResource, MAX_NATIVE_ENTRIES,
                           native_canonical as canonical, native_parts, digest)
from native_registry import GAMES, CLOUD_PROFILES, GAME_ID, native_identity

VERSION = "gaming-native-catalog/1"
DOMAIN = b"masqelec-native-catalog-v1\0"
PORT_SCHEMA = "masqelec-native-port/1"
NAVIGATION = "gaming-navigation/1"
LIBRARY = "11111111-2222-4333-8444-555555555555"
LIMIT = 2 * 1024**2
NAV_LIMIT = 8 * 1024**2


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and all(not unicodedata.category(c).startswith("C") for c in value))


def navigation_manifest(value):
    require(isinstance(value, dict) and set(value) == {"schema", "library", "revision", "bytes", "generation"}
            and value["schema"] == NAVIGATION and value["library"] == LIBRARY
            and type(value["revision"]) is int and 1 <= value["revision"] <= 2**53-1
            and type(value["bytes"]) is int and 0 < value["bytes"] <= NAV_LIMIT
            and digest(value["generation"]), "Invalid native navigation binding")
    return value


@dataclass(frozen=True)
class Catalog:
    raw: bytes
    generation: str
    port_id: str
    title: str
    variant: str
    revision: str
    remote_root: str
    data_bytes: int
    plan: NativePlan | None

    def supported_target(self, target):
        """Only a registry candidate; does not prove a runtime is installed."""
        profile = CLOUD_PROFILES.get(self.port_id)
        return self.plan is not None and profile is not None and target in profile.targets


def authenticate(envelope, expected_navigation, *, key_reader=pinned_key):
    """Verify canonical G2 signature and exact authenticated navigation binding.

    `expected_navigation` must be obtained by the trusted navigation consumer,
    never reconstructed from the sidecar itself. Key injection is for tests.
    No producer-supplied runtime target is permitted to authorize execution.
    """
    navigation_manifest(expected_navigation)
    require(isinstance(envelope, dict) and set(envelope) == {"body", "signature"}, "Invalid native envelope")
    raw = canonical(envelope)
    require(0 < len(raw) <= LIMIT, "Native envelope limit")
    body = envelope["body"]
    require(isinstance(body, dict) and set(body) == {"schema", "navigation", "port"}
            and body["schema"] == VERSION and navigation_manifest(body["navigation"]) == expected_navigation,
            "Native catalog generation mismatch")
    signature = envelope["signature"]
    require(isinstance(signature, str) and len(signature) == 88, "Invalid native signature encoding")
    sig = b64decode(signature, validate=True)
    require(len(sig) == 64 and b64encode(sig).decode("ascii") == signature, "Invalid native signature encoding")
    _verify(DOMAIN + sha(canonical(body)).encode("ascii"), sig, key_reader())
    row = body["port"]
    require(isinstance(row, dict) and set(row) == {"schema", "port_id", "title", "platform", "variant",
            "revision", "remote_root", "engine", "runtime_targets", "entries", "data_bytes"}
            and row["schema"] == PORT_SCHEMA and row["platform"] == "ports"
            and isinstance(row["port_id"], str) and GAME_ID.fullmatch(row["port_id"])
            and text(row["title"], 256) and text(row["variant"], 64)
            and digest(row["revision"]) and isinstance(row["remote_root"], str), "Invalid native port identity")
    root = native_parts(row["remote_root"])
    require(len(root) == 4 and root[0] == "ports" and root[2:] == ("revisions", row["revision"])
            and GAME_ID.fullmatch(root[1]), "Invalid native resource root")
    engine = row["engine"]
    require(isinstance(engine, dict) and set(engine) == {"name", "abi", "adapter", "sha256"}
            and text(engine["name"], 128) and re.fullmatch(r"[A-Za-z0-9._-]+", engine["name"])
            and engine["name"] not in {".", ".."} and engine["abi"] in ("armhf", "aarch64")
            and text(engine["adapter"], 128) and re.fullmatch(r"[A-Za-z0-9._-]+", engine["adapter"])
            and digest(engine["sha256"]), "Invalid native engine identity")
    targets = row["runtime_targets"]
    require(isinstance(targets, list) and len(targets) <= 16 and all(text(t, 64) for t in targets)
            and len(set(targets)) == len(targets), "Invalid native producer hints")
    entries = row["entries"]
    require(isinstance(entries, list) and 0 < len(entries) <= MAX_NATIVE_ENTRIES,
            "Native inventory limit")
    files, dirs, names, aliases = [], [], {}, set()
    for item in entries:
        require(isinstance(item, dict) and item.get("kind") in ("file", "directory"), "Invalid native entry")
        file = item["kind"] == "file"
        require(set(item) == ({"path", "kind", "bytes", "sha256"} if file else {"path", "kind"}),
                "Invalid native entry fields")
        path = item["path"]
        parts = native_parts(path)
        folded = tuple(unicodedata.normalize("NFC", part).casefold() for part in parts)
        require(folded not in aliases, "Native inventory collision")
        aliases.add(folded)
        names[parts] = item["kind"]
        if file:
            files.append(NativeResource(path, item["bytes"], item["sha256"]))
        else:
            dirs.append(path)
    require(list(names) == sorted(names, key=lambda parts: "/".join(parts))
            and all(len(p) == 1 or names.get(p[:-1]) == "directory" for p in names)
            and all(len(p) > 1 or kind == "directory" for p, kind in names.items())
            and sha(canonical(entries)) == row["revision"]
            and type(row["data_bytes"]) is int and 0 < row["data_bytes"] == sum(f.size for f in files) <= 2**53-1,
            "Native inventory/revision mismatch")
    port, variant = row["port_id"], row["variant"]
    profile = CLOUD_PROFILES.get(port)
    registration = GAMES.get(port)
    plan = None
    if profile is not None and registration is not None and variant in profile.variants:
        expected = registration.variants.get(engine["abi"])
        require(expected is not None and (expected.binary, expected.adapter, expected.sha256) ==
                (engine["name"], engine["adapter"], engine["sha256"])
                and root[1] == registration.folder, "Native engine or folder differs from local registry")
        plan = NativePlan(expected_navigation["library"], native_identity(port, variant), row["revision"],
                          sha(raw), "ports", profile.marker, tuple(files), port, variant, tuple(dirs))
    return Catalog(raw, expected_navigation["generation"], port, row["title"], variant,
                   row["revision"], row["remote_root"], row["data_bytes"], plan)
