# SPDX-License-Identifier: GPL-2.0-or-later
"""Consumer for Cloud R30-C gaming-download/1; never enables the provider.

Contract pinned to e230e5ee68243e8260095d2b58f925977f2a42f4.
The trusted owner selects the catalog identity and owns all destination I/O.
"""
from base64 import b64decode, b64encode
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
from tempfile import TemporaryDirectory

from download_plan import Plan, Resource, digest, relative_parts
from gaming_mixed import canonical
from gaming_v1 import ProtocolError, unique_object, uuid_text
from gaming_ipc import DOWNLOAD, DOWNLOAD_OPS, DOWNLOAD_NAVIGATION, DOWNLOAD_NAV_OPS

LIBRARY = "11111111-2222-4333-8444-555555555555"
KEY = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/gaming-navigation-v1/navigation-public.pem")
KEY_SHA256 = "4c1566b8a16ffe5c29ae258b90fd45da579ef313340b726194529d8546f7d504"
DOMAIN = b"masqelec-gaming-download-manifest-v1\0"
BLOCK = 1048576
PAGE = 32768
MAX_MANIFEST = 8388608
MAX_RESOURCES = 32
HEX_ID = re.compile(r"[0-9a-f]{32}")
GAME_ID = re.compile(r"gc-[0-9a-f]{32}")
REDACTED = {"__macosx", "saves", "savestates", "states", "screenshots", "userdata", "backups"}
ROLES = {"primary", "parent", "arcade_bios", "chd", "track", "bios"}
STATES = {"RUNNING", "PAUSING", "PAUSED", "CANCELLING", "RECOVERING", "BLOCKED", "CANCELLED", "COMPLETED"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, message="Invalid gaming-download response"):
    if not ok:
        raise ValueError(message)


def match(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def decode64(value, size):
    require(isinstance(value, str) and len(value) == 4*((size+2)//3))
    raw = b64decode(value, validate=True)
    require(len(raw) == size and b64encode(raw).decode("ascii") == value)
    return raw


def pinned_key():
    # The file belongs to Cloud, but its SHA-256 is compiled into our client.
    # No key accepted from a manifest, IPC reply, or frontend.
    fd = os.open(KEY, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1
                and 0 < info.st_size <= 4096, "Untrusted navigation key")
        raw = stream.read(4097)
    require(sha(raw) == KEY_SHA256, "Navigation key pin mismatch")
    return raw


def _verify(message, signature, key):
    require(type(key) is bytes and 0 < len(key) <= 4096)
    with TemporaryDirectory(prefix="masqelec-download-verify-") as dirname:
        folder = Path(dirname)
        public, body, sig = (folder / name for name in ("public", "body", "sig"))
        public.write_bytes(key)
        body.write_bytes(message)
        sig.write_bytes(signature)
        def run(*args):
            result = subprocess.run(["/usr/bin/openssl", *args], stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=10)
            require(result.returncode == 0, "Manifest signature rejected")
            return result.stdout
        der = run("pkey", "-pubin", "-in", str(public), "-outform", "DER")
        require(len(der) == 44 and der.startswith(bytes.fromhex("302a300506032b6570032100")),
                "Expected Ed25519 navigation key")
        run("pkeyutl", "-verify", "-pubin", "-inkey", str(public), "-rawin",
            "-in", str(body), "-sigfile", str(sig))


@dataclass(frozen=True)
class WireResource:
    identity: str
    local_path: str
    blocks: tuple[str, ...]


@dataclass(frozen=True)
class Manifest:
    raw: bytes
    plan: Plan
    resources: tuple[WireResource, ...]


def authenticate(raw, *, library, game, revision, system, manifest_digest,
                 key_reader=pinned_key):
    """Authenticate canonical envelope and map the supported manual USB subset.

    Unsupported closures (arcade BIOS/parent, other optical engines, ports) fail
    before USB admission; never flatten or drop a signed dependency.
    """
    require(type(raw) is bytes and 0 < len(raw) <= MAX_MANIFEST and digest(manifest_digest)
            and sha(raw) == manifest_digest)
    envelope = json.loads(raw, object_pairs_hook=unique_object,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
    require(isinstance(envelope, dict) and set(envelope) == {"body", "signature"}
            and canonical(envelope) == raw)
    body = envelope["body"]
    require(isinstance(body, dict) and set(body) == {"schema", "library", "game_id",
            "resource_revision", "system", "romset", "entrypoint", "total_bytes", "resources"})
    require(body["schema"] == DOWNLOAD and library == LIBRARY == body["library"]
            and match(GAME_ID, game) and body["game_id"] == game
            and digest(revision) and body["resource_revision"] == revision
            and body["system"] == system and body["romset"] is None
            and type(body["total_bytes"]) is int and 0 < body["total_bytes"] <= 2**53-1
            and isinstance(body["resources"], list) and 1 <= len(body["resources"]) <= MAX_RESOURCES)
    _verify(DOMAIN + sha(canonical(body)).encode("ascii"),
            decode64(envelope["signature"], 64), key_reader())
    local, wire, seen = [], [], set()
    for i, item in enumerate(body["resources"]):
        require(isinstance(item, dict) and set(item) == {"id", "path", "kind", "bytes",
                "revision", "sha256", "range_integrity"})
        parts = relative_parts(item["path"])
        require(len(parts) >= 3 and parts[:2] == ("roms", system)
                and not (set(p.casefold() for p in parts) & REDACTED),
                "Unsupported download destination closure")
        require(item["id"] == "r-" + sha(item["path"].encode("utf-8"))[:32]
                and item["id"] not in seen and item["kind"] in ROLES
                and item["kind"] == ("primary" if i == 0 else "track")
                and digest(item["revision"]))
        seen.add(item["id"])
        resource = Resource("/".join(parts[2:]), item["bytes"], item["sha256"])
        integrity = item["range_integrity"]
        require(isinstance(integrity, dict) and set(integrity) == {"chunk_bytes", "digests"}
                and type(integrity["chunk_bytes"]) is int and integrity["chunk_bytes"] == BLOCK
                and isinstance(integrity["digests"], list)
                and len(integrity["digests"]) == (resource.size + BLOCK - 1)//BLOCK
                and all(digest(x) for x in integrity["digests"]))
        if i == 0:
            require(item["path"] == body["entrypoint"] and item["revision"] == revision
                    and game == "gc-" + sha((library + "\0" + item["path"]).encode())[:32])
        local.append(resource)
        wire.append(WireResource(item["id"], resource.path, tuple(integrity["digests"])))
    require(sum(r.size for r in local) == body["total_bytes"])
    plan = Plan(library, game, revision, manifest_digest, system, local[0].path, tuple(local))
    # Cloud R30-C explicitly excludes multi-disc playlists.
    require(PurePosixPath(plan.entrypoint).suffix.lower() != ".m3u")
    return Manifest(raw, plan, tuple(wire))


@dataclass(frozen=True)
class State:
    transfer_id: str
    state: str
    epoch: int
    source_quiescent: bool

    @property
    def stopped(self):
        return self.source_quiescent and self.state in {"PAUSED", "CANCELLED", "COMPLETED"}


@dataclass(frozen=True)
class NavigationState:
    token: str
    phase: str
    source_quiescent: bool
    authorized: bool
    transfer_id: str | None
    transfer_epoch: int | None
    transfer_state: str | None


class Client:
    def __init__(self, gateway, *, authorized_pilot=False):
        if authorized_pilot is not True or gateway.role() != "MASTER":
            raise PermissionError("R30-C MASTER pilot not authorized")
        self.gateway = gateway
        caps = self._call("capabilities")
        expect = {"block_bytes": BLOCK, "manifest_page_bytes": PAGE,
                  "manifest_max_bytes": MAX_MANIFEST, "max_resources": MAX_RESOURCES,
                  "active_transfers": 1, "concurrent_reads": 1,
                  "destination_owner": "EMUELEC", "progress_owner": "EMUELEC",
                  "production": False}
        extras = {"extensions"} if "extensions" in caps else set()
        self.navigation_admission = caps.get("extensions") == [DOWNLOAD_NAVIGATION]
        require(not extras or self.navigation_admission, "Unsupported download extension")
        operations = DOWNLOAD_OPS | (DOWNLOAD_NAV_OPS if self.navigation_admission else set())
        require(set(caps) == {"version", "result", "operations", *expect, *extras}
                and isinstance(caps["operations"], list)
                and len(caps["operations"]) == len(operations)
                and set(caps["operations"]) == operations
                and all(type(caps[k]) is type(v) and caps[k] == v for k,v in expect.items()),
                "Unsupported R30-C capabilities")

    def _call(self, operation, **fields):
        response = self.gateway.download(operation, **fields)
        require(isinstance(response, dict) and response.get("version") == DOWNLOAD)
        if response.get("result") == "BLOCKED":
            reason = response.get("reason")
            raise ProtocolError("Cloud download blocked", code=reason if isinstance(reason,str) else "INVALID_RESPONSE")
        require(response.get("result") == "OK")
        return response

    def navigation(self, operation, *, boot, session, token=None, ready=None):
        """Strict R30-C-FIX1 navigation-admission/1 response validation."""
        require(self.navigation_admission and operation in DOWNLOAD_NAV_OPS
                and uuid_text(boot) and uuid_text(session), "Navigation admission unavailable")
        fields = dict(boot=boot, session=session)
        if operation in {"launch-pause", "navigation-return"}:
            require(match(HEX_ID, token))
            fields["token"] = token
        else:
            require(token is None)
        if operation == "launch-pause":
            require(type(ready) is bool)
            fields["writer_quiescent"] = ready
        elif operation in {"navigation-enter", "navigation-return"}:
            require(ready is True)
            fields["frontend_ready"] = True
        else:
            require(ready is None)
        response = self._call(operation, **fields)
        require(set(response) == {"version", "result", "extension", "boot", "session",
                "token", "phase", "source_quiescent", "transfer_id", "transfer_epoch",
                "transfer_state", "navigation_authorized"}
                and response["extension"] == DOWNLOAD_NAVIGATION
                and (response["boot"], response["session"]) == (boot, session)
                and match(HEX_ID, response["token"])
                and isinstance(response["phase"], str)
                and response["phase"] in {"BROWSING", "PAUSING", "LAUNCH_READY"}
                and type(response["source_quiescent"]) is bool
                and type(response["navigation_authorized"]) is bool
                and (not response["navigation_authorized"] or response["phase"] == "BROWSING"))
        transfer = response["transfer_id"], response["transfer_epoch"], response["transfer_state"]
        require(transfer == (None, None, None) or (
                match(HEX_ID, transfer[0]) and type(transfer[1]) is int
                and 1 <= transfer[1] <= 2**63-1 and isinstance(transfer[2], str) and transfer[2] in STATES
                and transfer[2] not in {"CANCELLED", "COMPLETED"}))
        if operation == "launch-pause":
            require(response["token"] == token and response["phase"] in {"PAUSING", "LAUNCH_READY"})
        if operation in {"navigation-enter", "navigation-return"}:
            require(response["phase"] == "BROWSING" and response["navigation_authorized"])
        if operation == "navigation-return":
            require(response["token"] != token and response["source_quiescent"]
                    and transfer[2] in {None, "PAUSED"})
        if response["phase"] == "LAUNCH_READY":
            require(not response["navigation_authorized"])
            # Status can report an existing fence even while source proof is
            # uncertain; the host must check quiescence again before launch.
            if response["source_quiescent"]:
                require(transfer[2] in {None, "PAUSED"})
        return NavigationState(response["token"], response["phase"], response["source_quiescent"],
                               response["navigation_authorized"], *transfer)

    def catalog_manifest(self, navigation, system, game):
        """Use a fresh trusted Navigation snapshot, never a frontend revision."""
        from cloud_navigation import Navigation
        require(isinstance(navigation, Navigation) and navigation.storage == "UNVERIFIED")
        row = navigation.games.get(game)
        require(isinstance(row, dict) and row.get("platform") == system
                and digest(row.get("resource_revision")), "Catalog resource revision unavailable")
        result = self.manifest(library=navigation.library, game=game,
                               revision=row["resource_revision"], system=system)
        require(PurePosixPath(result.plan.entrypoint).suffix.lower() == "." + row["format"],
                "Catalog format differs from signed manifest")
        return result

    def manifest(self, *, library, game, revision, system, key_reader=pinned_key):
        require(library == LIBRARY and match(GAME_ID, game) and digest(revision))
        raw, expected, total = bytearray(), None, None
        while total is None or len(raw) < total:
            reply = self._call("manifest", game_id=game, resource_revision=revision,
                               offset=len(raw), manifest_digest=expected)
            require(set(reply) == {"version", "result", "manifest_digest", "total_bytes",
                                   "offset", "bytes", "sha256", "data"})
            if total is None:
                total, expected = reply["total_bytes"], reply["manifest_digest"]
                require(type(total) is int and 0 < total <= MAX_MANIFEST and digest(expected))
            count = min(PAGE, total-len(raw))
            require(reply["manifest_digest"] == expected and type(reply["total_bytes"]) is int
                    and reply["total_bytes"] == total and type(reply["offset"]) is int
                    and reply["offset"] == len(raw) and type(reply["bytes"]) is int
                    and reply["bytes"] == count)
            page = decode64(reply["data"], count)
            require(sha(page) == reply["sha256"])
            raw.extend(page)
        return authenticate(bytes(raw), library=library, game=game, revision=revision,
                            system=system, manifest_digest=expected, key_reader=key_reader)

    def _state(self, reply, manifest, transfer_id=None):
        p = manifest.plan
        require(set(reply) == {"version", "result", "transfer_id", "game_id", "resource_revision",
                    "manifest_digest", "state", "epoch", "total_bytes", "verified_source_bytes",
                    "reason", "source_quiescent"}
                and match(HEX_ID, reply["transfer_id"])
                and (transfer_id is None or reply["transfer_id"] == transfer_id)
                and (reply["game_id"], reply["resource_revision"], reply["manifest_digest"]) ==
                    (p.game, p.revision, p.manifest_sha256)
                and isinstance(reply["state"], str) and reply["state"] in STATES
                and type(reply["epoch"]) is int and 1 <= reply["epoch"] <= 2**63-1
                and type(reply["total_bytes"]) is int and reply["total_bytes"] == sum(f.size for f in p.files)
                and type(reply["verified_source_bytes"]) is int
                and 0 <= reply["verified_source_bytes"] <= reply["total_bytes"]
                and (reply["reason"] is None or isinstance(reply["reason"], str))
                and type(reply["source_quiescent"]) is bool
                and (not reply["source_quiescent"] or reply["state"] in {"PAUSED","CANCELLED","COMPLETED"}))
        if reply["state"] == "COMPLETED":
            require(reply["verified_source_bytes"] == reply["total_bytes"])
        return State(reply["transfer_id"], reply["state"], reply["epoch"], reply["source_quiescent"])

    def start(self, manifest, request_id):
        require(match(HEX_ID, request_id))
        p = manifest.plan
        return self._state(self._call("start", request_id=request_id, game_id=p.game,
                          resource_revision=p.revision, manifest_digest=p.manifest_sha256), manifest)

    def control(self, manifest, operation, transfer_id, *, epoch=None):
        require(match(HEX_ID, transfer_id) and operation in {"status","pause","resume","cancel","reconcile"})
        fields = {"transfer_id": transfer_id}
        if operation == "resume":
            require(type(epoch) is int and epoch >= 1)
            fields["epoch"] = epoch
        else:
            require(epoch is None)
        return self._state(self._call(operation, **fields), manifest, transfer_id)

    def complete(self, manifest, transfer_id, *, verify_publication):
        require(match(HEX_ID, transfer_id) and verify_publication() is True,
                "Local publication not verified")
        return self._state(self._call("complete", transfer_id=transfer_id,
                           manifest_digest=manifest.plan.manifest_sha256, verified=True), manifest, transfer_id)

    def read(self, manifest, state, path, offset, count):
        require(state.state == "RUNNING" and not state.source_quiescent)
        resource = next((r for r in manifest.resources if r.local_path == path), None)
        file = next((r for r in manifest.plan.files if r.path == path), None)
        require(resource is not None and file is not None and type(offset) is int
                and 0 <= offset < file.size and offset % BLOCK == 0
                and type(count) is int and count == min(BLOCK, file.size-offset))
        response = self._call("read", transfer_id=state.transfer_id, epoch=state.epoch,
                              resource_id=resource.identity, offset=offset, count=count)
        require(set(response) == {"version","result","transfer_id","epoch","resource_id",
                                 "offset","bytes","sha256","data"}
                and response["transfer_id"] == state.transfer_id and type(response["epoch"]) is int
                and response["epoch"] == state.epoch and response["resource_id"] == resource.identity
                and type(response["offset"]) is int and response["offset"] == offset
                and type(response["bytes"]) is int and response["bytes"] == count)
        raw = decode64(response["data"], count)
        require(response["sha256"] == sha(raw) == resource.blocks[offset//BLOCK],
                "Signed download block integrity mismatch")
        return raw
