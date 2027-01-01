# SPDX-License-Identifier: GPL-2.0-or-later
"""R26-N23 native mixed-session consumer; G8C experimental grant only.

All callers must obtain an authenticated G2 Catalog and the current admitted
navigation/mixed view. E3-B calls this through the existing root mixed session only after the
separately negotiated G10 grant. It reuses Mixed and the supervisor journal,
never a second controller or a raw Cloud mount.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat
import time
from uuid import uuid4

from gaming_v1 import ProtocolError, uuid_text, reason_code
from gaming_mixed import VERSION, expires
from native_cloud_catalog import Catalog, LIBRARY
from native_registry import native_identity, CLOUD_PROFILES
from path_trust import descriptor_mount, unescape
from download_plan import digest

EXTENSION = "native-tree/1"
SQUASHFS = "native-squashfs/1"
SQ_LIMITS = {"integrity": ["DM_VERITY"], "readonly": True, "cache_bytes": 6 * 1024**3,
             "reserve_bytes": 4 * 1024**3, "prepare_timeout_seconds": 600,
             "status_poll_ms": 1000, "progressive": True}


def extensions(transport):
    if transport == SQUASHFS:
        return [EXTENSION, SQUASHFS]
    if transport == EXTENSION:
        return [EXTENSION]
    raise ValueError("Unknown native transport")


def journal_transport(state):
    transport = state.get("mixed_native_transport") or EXTENSION
    extensions(transport)
    return transport


def progress(raw):
    keys = {"phase", "bytes_verified", "bytes_total", "bytes_required", "background_rate"}
    phases = {"VALIDATING", "PRELOADING", "READY", "RUNNING", "MEDIA", "FOREGROUND",
              "PRESSURE", "PRESSURE_UNKNOWN", "THROTTLED", "PAUSED", "COMPLETE"}
    require(isinstance(raw, dict) and set(raw) == keys and isinstance(raw["phase"], str) and raw["phase"] in phases,
            "Invalid SquashFS progress")
    done, total, needed, rate = (raw[k] for k in ("bytes_verified", "bytes_total",
                                                "bytes_required", "background_rate"))
    require(type(done) is int and done >= 0 and type(rate) is int and rate >= 0,
            "Invalid SquashFS progress counts")
    require((raw["phase"] == "VALIDATING" and (total is None or type(total) is int and total > 0) and needed is None and done == 0)
            or (type(total) is int and type(needed) is int and 0 <= needed <= total
                and 0 <= done <= total and total > 0), "Invalid SquashFS progress bounds")
    return raw.copy()


ROOT = Path("/run/masqelec-cloud-quiesce")
REQUIRED_FLAGS = frozenset({"ro", "noexec", "nosuid", "nodev"})
CACHE_BYTES = 512 * 1024**2
# G10 authenticates the complete signed index/resolver and native envelope
# on every native grant. This is not a cheap ordinary capability probe.
GRANT_TIMEOUT = 30
LIMITS = {"entries": 10000, "manifest_bytes": 2 * 1024**2,
          "max_file_bytes": 2**34, "integrity": ["FILE_SHA256"],
          "readonly": True, "cache_bytes": CACHE_BYTES}
NATIVE_KEYS = {"port_id", "variant", "resource_revision", "manifest_digest"}
SELECTION_KEYS = {"library", "generation", "system", "game", "reservation", "native"}


def require(ok, message, code="NATIVE_SELECTION_UNVERIFIED"):
    if not ok:
        raise ProtocolError(message, code=code)


def navigation_id(library, port_id, variant):
    """Proposed G3/E2 signed mapping. Distinct from np local library identity."""
    require(uuid_text(library), "Invalid native library")
    native_identity(port_id, variant)
    return "gc-" + hashlib.sha256((library + "\0" + port_id + "\0" + variant).encode()).hexdigest()[:32]


@dataclass(frozen=True)
class Selection:
    library: str
    generation: str
    game: str
    reservation: str
    port_id: str
    variant: str
    revision: str
    manifest_digest: str
    total_bytes: int
    expires_at: float
    transport: str = EXTENSION

    @property
    def native(self):
        return {"port_id": self.port_id, "variant": self.variant,
                "resource_revision": self.revision, "manifest_digest": self.manifest_digest}

    @property
    def fields(self):
        return {"library": self.library, "generation": self.generation, "system": "ports",
                "game": self.game, "reservation": self.reservation, "native": self.native}

    @property
    def identity(self):
        return native_identity(self.port_id, self.variant)

    @classmethod
    def bind(cls, catalog, navigation, pinned, target, now, transport=EXTENSION):
        extensions(transport)
        require(isinstance(catalog, Catalog) and catalog.plan is not None
                and catalog.supported_target(target), "Native engine/target not locally registered")
        plan = catalog.plan
        require(plan.library == navigation.library == pinned.library
                and catalog.generation == navigation.generation == pinned.generation
                and now < pinned.expires_at, "Native navigation or mixed generation changed")
        game = navigation_id(plan.library, catalog.port_id, catalog.variant)
        nav = navigation.games.get(game, {})
        mixed = pinned.platforms.get("ports", {}).get(game, {})
        # The authenticated navigation row must exist. Never infer one from a
        # producer title, a .native stub, local np id, or a filename.
        require(nav.get("platform") == "ports" and nav.get("format") == "native"
                and nav.get("availability") == "UNVERIFIED"
                and nav.get("resource_revision") == catalog.revision
                and mixed.get("format") == "native" and mixed.get("romset") is None
                and mixed.get("content_set") is False
                and mixed.get("strategy") == "REMOTE_READ"
                and mixed.get("availability") == "UNVERIFIED",
                "Missing exact authenticated native navigation selection")
        require(transport == SQUASHFS or max(f.size for f in plan.files) <= CACHE_BYTES, "Native file exceeds G3 cache",
                "NATIVE_CACHE_LIMIT")
        return cls(plan.library, catalog.generation, game, str(uuid4()), catalog.port_id,
                   catalog.variant, catalog.revision, plan.manifest_sha256, catalog.data_bytes,
                   pinned.expires_at, transport)


def validate_fields(fields):
    require(isinstance(fields, dict) and set(fields) == SELECTION_KEYS
            and fields["library"] == LIBRARY and uuid_text(fields["reservation"])
            and digest(fields["generation"]) and fields["system"] == "ports",
            "Invalid persisted native reservation")
    native = fields["native"]
    require(isinstance(native, dict) and set(native) == NATIVE_KEYS
            and isinstance(native["port_id"], str) and isinstance(native["variant"], str)
            and native["port_id"] in CLOUD_PROFILES
            and native["variant"] in CLOUD_PROFILES[native["port_id"]].variants
            and digest(native["resource_revision"]) and digest(native["manifest_digest"])
            and fields["game"] == navigation_id(fields["library"], native["port_id"], native["variant"]),
            "Invalid persisted native selection")
    return fields


def negotiate(client, transport=EXTENSION):
    requested = extensions(transport)
    limits = SQ_LIMITS if transport == SQUASHFS else LIMITS
    """Explicit draft capability; never infer a grant from G2 or base mixed."""
    try:
        response = client.call("capabilities", timeout=GRANT_TIMEOUT, extensions=requested)
    except ProtocolError as error:
        print("R26 NATIVE_GRANT=HOLD reason=" +
              reason_code({"reason": error.code}, "NATIVE_GRANT_IPC_FAILED"), flush=True)
        raise
    require(isinstance(response, dict), "Native capability response malformed",
            "NATIVE_CAPABILITY_UNVERIFIED")
    if response.get("result") == "BLOCKED":
        print("R26 NATIVE_GRANT=HOLD reason=" +
              reason_code(response, "NATIVE_CAPABILITY_UNAVAILABLE"), flush=True)
        return False
    advertised = response.get("extensions", [])
    require(isinstance(advertised, list), "Native capability echo malformed",
            "NATIVE_CAPABILITY_UNVERIFIED")
    if response.get("result") == "OK" and transport not in advertised:
        print("R26 NATIVE_GRANT=HOLD reason=EXTENSION_NOT_GRANTED", flush=True)
        return False
    caps = response.get("native_limits")
    require(response.get("version") == VERSION and response.get("result") == "OK"
            and response.get("extensions") == requested
            and response.get("capabilities") == [VERSION]
            and type(response.get("gaming")) is int and response["gaming"] == 1
            and isinstance(response.get("preparation"), list) and "REMOTE_READ" in response["preparation"]
            and isinstance(caps, dict) and set(caps) == set(limits)
            and all(type(caps[k]) is type(v) and caps[k] == v for k,v in limits.items()),
            "Native-tree capability incompatible", "NATIVE_CAPABILITY_UNVERIFIED")
    print("R26 NATIVE_GRANT=PASS", flush=True)
    return True


def explicit_view(client, ordinary, catalog, navigation, target, transport=EXTENSION):
    """G8C: separate grant, then extend the existing ROM pin, never reopen it."""
    from gaming_mixed import parse_view
    if not getattr(client, "direct_content", False) or not ordinary.direct:
        print("R26 NATIVE_VIEW=HOLD reason=ORDINARY_PIN_NOT_EXTENDED", flush=True)
        return None
    if not negotiate(client, transport):
        return None
    response = client.call("view", timeout=GRANT_TIMEOUT, extensions=extensions(transport))
    if response.get("result") == "BLOCKED":
        raise ProtocolError("Cloud native view refused",
                            code=reason_code(response, "NATIVE_VIEW_UNAVAILABLE"))
    require(response.get("version") == VERSION and response.get("extensions") == extensions(transport)
            and response.get("boot") == client.boot and response.get("session") == client.session,
            "Native view identity mismatch")
    pinned = parse_view(response, client.clock(), extended=True)
    require(pinned.library == ordinary.library and pinned.generation == ordinary.generation
            and pinned.expires_at == ordinary.expires_at,
            "Native view changed the existing ROM pin")
    selection = Selection.bind(catalog, navigation, pinned, target, client.clock(), transport)
    remaining = {system: dict(rows) for system, rows in pinned.platforms.items()}
    del remaining["ports"][selection.game]
    if not remaining["ports"] and "ports" not in ordinary.platforms:
        del remaining["ports"]
    require(remaining == ordinary.platforms, "Native view changed ordinary rows")
    print("R26 NATIVE_VIEW=PASS generation=" + pinned.generation, flush=True)
    return pinned


def projection_path(reservation, transport=EXTENSION):
    require(uuid_text(reservation), "Invalid native reservation UUID")
    if transport == SQUASHFS:
        return Path("/run") / ("masqelec-j4-" + reservation.replace("-", "")) / "mount"
    return ROOT / ("projection-" + reservation)


def projection_source(reservation):
    return "masqelec-cloud-" + projection_path(reservation).name


@dataclass(frozen=True)
class Mount:
    mount_id: int
    device: str
    root: str
    target: Path
    fs: str
    source: str
    options: frozenset
    super_options: frozenset = frozenset()


def parse_mounts(raw):
    rows = []
    for line in raw.splitlines():
        left, sep, right = line.partition(" - ")
        l, r = left.split(), right.split()
        require(sep and len(l) >= 6 and len(r) == 3, "Projection mountinfo invalid")
        rows.append(Mount(int(l[0]), l[2], unescape(l[3]), Path(unescape(l[4])),
                          r[0], unescape(r[1]), frozenset(l[5].split(",")), frozenset(r[2].split(","))))
    require(rows and len({m.mount_id for m in rows}) == len(rows), "Projection mountinfo ambiguous")
    return tuple(rows)


def mounts():
    return parse_mounts(Path("/proc/self/mountinfo").read_text())


@dataclass(frozen=True)
class Offer:
    reservation: str
    mount_id: int
    transport: str = EXTENSION
    device: str = ""
    source: str = ""

    @classmethod
    def validate(cls, raw, selection):
        if selection.transport == SQUASHFS:
            import re
            keys = {"root", "mount_id", "device", "source", "integrity",
                    "readonly", "noexec", "nosuid", "nodev"}
            require(isinstance(raw, dict) and set(raw) == keys
                    and raw["root"] == str(projection_path(selection.reservation, SQUASHFS))
                    and type(raw["mount_id"]) is int and raw["mount_id"] > 0
                    and isinstance(raw["device"], str) and re.fullmatch(r"[0-9]+:[0-9]+", raw["device"])
                    and isinstance(raw["source"], str) and raw["source"].startswith("/dev/")
                    and raw["integrity"] == "DM_VERITY"
                    and all(raw[k] is True for k in ("readonly", "noexec", "nosuid", "nodev")),
                    "SquashFS projection descriptor unverified", "NATIVE_PROJECTION_UNVERIFIED")
            return cls(selection.reservation, raw["mount_id"], SQUASHFS, raw["device"], raw["source"])
        keys = {"root", "mount_id", "integrity", "readonly", "noexec", "nosuid", "nodev",
                "resource_revision", "manifest_digest"}
        require(isinstance(raw, dict) and set(raw) == keys
                and raw["root"] == str(projection_path(selection.reservation))
                and type(raw["mount_id"]) is int and raw["mount_id"] > 0
                and raw["integrity"] == "FILE_SHA256"
                and all(raw[k] is True for k in ("readonly", "noexec", "nosuid", "nodev"))
                and raw["resource_revision"] == selection.revision
                and raw["manifest_digest"] == selection.manifest_digest,
                "Native projection descriptor unverified", "NATIVE_PROJECTION_UNVERIFIED")
        return cls(selection.reservation, raw["mount_id"])

    def verify_mount(self, rows):
        if self.transport == SQUASHFS:
            path = projection_path(self.reservation, SQUASHFS)
            related = [m for m in rows if m.target.is_relative_to(path.parent)
                       or m.device == self.device or m.source == self.source]
            require(len(related) == 1, "SquashFS projection absent or aliased", "NATIVE_PROJECTION_UNVERIFIED")
            m = related[0]
            require(m.target == path and m.source == self.source and m.device == self.device
                    and m.mount_id == self.mount_id and m.root == "/" and m.fs == "squashfs"
                    and REQUIRED_FLAGS <= m.options and "ro" in m.super_options,
                    "SquashFS mount proof changed", "NATIVE_PROJECTION_UNVERIFIED")
            return m
        path, source = projection_path(self.reservation), projection_source(self.reservation)
        related = [m for m in rows if m.target.is_relative_to(path) or m.source == source]
        require(len(related) == 1, "Native projection absent or has aliases/submounts",
                "NATIVE_PROJECTION_UNVERIFIED")
        m = related[0]
        require(m.target == path and m.source == source and m.mount_id == self.mount_id
                and m.root == "/" and (m.fs == "fuse" or m.fs.startswith("fuse."))
                and REQUIRED_FLAGS <= m.options, "Native FUSE mount identity or flags changed",
                "NATIVE_PROJECTION_UNVERIFIED")
        return m


def absent(reservation, *, reader=mounts, transport=EXTENSION):
    if transport == SQUASHFS:
        work = projection_path(reservation, SQUASHFS).parent
        require(not any(m.target.is_relative_to(work) for m in reader()),
                "SquashFS projection remains mounted", "NATIVE_RECOVERY_PENDING")
        require(not os.path.lexists(work), "SquashFS work directory remains", "NATIVE_RECOVERY_PENDING")
        return
    path, source = projection_path(reservation), projection_source(reservation)
    require(not any(m.target.is_relative_to(path) or m.source == source for m in reader()),
            "Native projection remains mounted", "NATIVE_RECOVERY_PENDING")
    for item in (path, ROOT / ("projection-fault-" + reservation)):
        try:
            item.lstat()
        except FileNotFoundError:
            continue
        raise ProtocolError("Native projection path remains", code="NATIVE_RECOVERY_PENDING")


@contextmanager
def pin(offer, roots, *, reader=mounts):
    """Pin only top-level RO data descriptors: no read/open of game files."""
    require(isinstance(roots, tuple) and roots and all(r in {"gamedata", "embedded"} for r in roots)
            and len(roots) == len(set(roots)), "Unregistered native projection roots")
    flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    path = projection_path(offer.reservation, offer.transport)
    with ExitStack() as stack:
        expected = offer.verify_mount(reader())
        parent = os.open(path.parent, flags)
        stack.callback(os.close, parent)
        info = os.fstat(parent)
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077,
                "Untrusted Cloud projection owner")
        base = os.open(path.name, flags, dir_fd=parent)
        stack.callback(os.close, base)
        fds = {}
        def check(fd):
            info = os.fstat(fd)
            require(descriptor_mount(fd) == expected.mount_id and stat.S_ISDIR(info.st_mode)
                    and (not info.st_mode & 0o6000 if offer.transport == SQUASHFS
                         else info.st_uid == 0 and not info.st_mode & 0o6222),
                    "Untrusted native directory descriptor", "NATIVE_PROJECTION_UNVERIFIED")
        check(base)
        for name in roots:
            fd = os.open(name, flags, dir_fd=base)
            stack.callback(os.close, fd)
            check(fd)
            fds[name] = fd

        def revalidate():
            require(offer.verify_mount(reader()) == expected, "Native projection replaced",
                    "NATIVE_PROJECTION_UNVERIFIED")
            check(base)
            for fd in fds.values():
                check(fd)
        revalidate()
        yield {name: Path(f"/proc/{os.getpid()}/fd/{fd}") for name,fd in fds.items()}, revalidate


class NativeStatusRace(ProtocolError):
    """Authenticated status refusal that may coincide with process exit."""


class Reservation:
    """One existing mixed reservation. Never clear a journal on unknown IPC."""
    def __init__(self, client, journal, selection):
        self.client, self.journal, self.selection = client, journal, selection
        self.phase = "NEW"
        self.offer = None
        self.progress = None
        self.reason = None
        self.busy_status = 0
        self.running_confirmed_at = None
        self.running_expires_at = None

    def _call(self, operation):
        for attempt in range(3):
            try:
                return self.client.call(operation, extensions=extensions(self.selection.transport), **self.selection.fields)
            except ProtocolError as error:
                if (self.selection.transport != SQUASHFS or error.code != "BUSY_NOT_DISPATCHED"
                        or attempt == 2):
                    raise
                time.sleep(1)

    def _identity(self, response, allowed):
        require(isinstance(response, dict) and response.get("version") == VERSION
                and response.get("result") in allowed and response.get("extensions") == extensions(self.selection.transport)
                and response.get("boot") == self.client.boot
                and response.get("session") == self.client.session
                and all(response.get(k) == v for k,v in self.selection.fields.items()),
                "Native reservation response changed", "NATIVE_RESERVATION_UNVERIFIED")

    def _progress(self, response):
        if self.selection.transport == SQUASHFS:
            self.progress = progress(response.get("progress"))
            if response["result"] in {"PREPARED", "OFFERED", "RUNNING"}:
                require(self.progress["bytes_required"] is not None
                        and self.progress["bytes_verified"] >= self.progress["bytes_required"],
                        "SquashFS preload incomplete")

    def _active(self, response, result):
        self._identity(response, {result})
        require(response.get("strategy") == "REMOTE_READ"
                and type(response.get("bytes")) is int and response["bytes"] == self.selection.total_bytes
                and expires(response.get("expires_at"), self.client.clock(), 120),
                "Native reservation size, strategy or deadline changed", "NATIVE_RESERVATION_UNVERIFIED")

    def _preparation(self, response):
        self._identity(response, {"PREPARING", "PREPARED", "CANCELLED"})
        if response["result"] == "PREPARED":
            self._active(response, "PREPARED")
        if response["result"] == "CANCELLED":
            self.reason = reason_code(response, "FAILED")
        else:
            self._progress(response)
        self.phase = response["result"]
        return self.phase

    def prepare(self):
        require(self.phase == "NEW" and not self.journal.state.get("mixed_reservation")
                and self.journal.state.get("mixed_native") is None,
                "Another Cloud reservation remains")
        extensions(self.selection.transport)
        validate_fields(self.selection.fields)
        require(type(self.selection.total_bytes) is int and self.selection.total_bytes > 0
                and self.client.clock() < self.selection.expires_at, "Native selection expired or invalid")
        # SquashFS was explicitly granted for this pinned view; prepare rechecks
        # the grant on Cloud. Do not fetch the expensive grant twice.
        if self.selection.transport != SQUASHFS:
            require(negotiate(self.client), "Cloud native capability not active", "NATIVE_CAPABILITY_UNAVAILABLE")
        # Persist before any side-effecting IPC. Recovery never guesses unknown.
        require(self.journal.state.get("cloud_boot") == self.client.boot
                and self.journal.state.get("cloud_session") == self.client.session,
                "Native reservation outside admitted Cloud session")
        self.journal.write("RUNNING", mixed_reservation=self.selection.reservation,
                           mixed_native=self.selection.fields,
                           **({"mixed_native_transport": SQUASHFS} if self.selection.transport == SQUASHFS else {}))
        self.phase = "UNCERTAIN"
        try:
            response = self._call("prepare")
        except ProtocolError as error:
            if self.selection.transport != SQUASHFS or error.code not in {"IPC_UNCERTAIN", "DISPATCH_UNCERTAIN"}:
                raise
            # A lost reply is not a failed prepare. Never allocate a new UUID.
            response = self._call("status")
        return self._preparation(response)

    def poll_preparation(self):
        require(self.phase == "PREPARING", "Native reservation not preparing")
        response = self._call("status")
        if (self.selection.transport == SQUASHFS and response.get("result") == "BLOCKED"
                and response.get("reason") in {"NATIVE_RECOVERY_PENDING", "BUSY"}):
            self._identity(response, {"BLOCKED"})
            return self.phase
        return self._preparation(response)

    def handoff(self):
        require(self.phase == "PREPARED", "Native reservation not prepared")
        self.phase = "UNCERTAIN"
        response = self._call("handoff")
        self._active(response, "OFFERED")
        self._progress(response)
        self.offer = Offer.validate(response.get("native_projection"), self.selection)
        self.phase = "OFFERED"
        return self.offer

    def attach(self, revalidate):
        # Called ONLY by the existing authenticated PID/cgroup worker gate.
        require(self.phase == "OFFERED" and self.offer is not None, "Native reservation not offered")
        revalidate()
        self.phase = "UNCERTAIN"
        response = self._call("attach")
        self._active(response, "RUNNING")
        self._progress(response)
        require(Offer.validate(response.get("native_projection"), self.selection) == self.offer,
                "Native projection changed at attach")
        revalidate()
        self.phase = "RUNNING"
        if self.selection.transport == SQUASHFS:
            self._confirm_lease(response)

    def check_running(self):
        require(self.phase == "RUNNING", "Native reservation not running")
        return self.confirm_running(self._call("status"))

    def fetch_running(self):
        require(self.phase == "RUNNING" and self.selection.transport == SQUASHFS,
                "Invalid adaptive status reservation")
        return self.client.call("status", single_status=True, extensions=extensions(SQUASHFS),
                                **self.selection.fields)

    def _confirm_lease(self, response):
        now = self.client.clock()
        require(expires(response.get("expires_at"), now, 120), "Native running lease expired",
                "NATIVE_RESERVATION_UNVERIFIED")
        self.running_confirmed_at = now
        self.running_expires_at = response["expires_at"]

    def running_interval(self):
        p = self.progress or {}
        total = p.get("bytes_total")
        return 10 if (p.get("phase") == "COMPLETE" and type(total) is int and total > 0
                      and p.get("bytes_verified") == total) else 5

    def running_deadline(self):
        return min(self.running_expires_at, self.running_confirmed_at + 30)

    def confirm_running(self, response, *, adaptive=False):
        if (self.selection.transport == SQUASHFS and response.get("result") == "BLOCKED"
                and response.get("reason") == "BUSY"):
            self._identity(response, {"BLOCKED"})
            if not adaptive:
                self.busy_status += 1
                require(self.busy_status <= 3, "SquashFS status repeatedly busy", "NATIVE_RECOVERY_PENDING")
            return False
        self.busy_status = 0
        if (self.selection.transport == SQUASHFS and response.get("result") == "BLOCKED"
                and response.get("reason") in {"GAME_INSTANCE_UNVERIFIED", "GAME_EXIT_UNVERIFIED"}):
            self._identity(response, {"BLOCKED"})
            raise NativeStatusRace("Cloud could not prove the running game", code=response["reason"])
        self._active(response, "RUNNING")
        self._progress(response)
        require(Offer.validate(response.get("native_projection"), self.selection) == self.offer,
                "Native projection changed during execution")
        if self.selection.transport == SQUASHFS:
            self._confirm_lease(response)
        return True

    def retire(self, platform, *, operation="reconcile"):
        from gaming_session import exited, clear_handoff
        require((operation == "reconcile" or operation == "release" and self.phase == "RUNNING"
                 or operation == "cancel" and self.phase in {"PREPARING", "PREPARED", "OFFERED", "CANCELLED"}) and
                self.journal.state.get("mixed_native") == self.selection.fields
                and self.journal.state.get("mixed_reservation") == self.selection.reservation
                and self.journal.state.get("cloud_boot") == self.client.boot
                and self.journal.state.get("cloud_session") == self.client.session,
                "Native reservation no longer owned")
        exited(platform)
        response = self._call(operation)
        # G10 revokes an asynchronous PREPARING worker first. Wait only
        # on its exact fenced response, never generate a second reservation.
        deadline = time.monotonic() + 30
        while (operation == "cancel" and response.get("result") == "BLOCKED"
               and response.get("reason") == "NATIVE_RECOVERY_PENDING"):
            self._identity(response, {"BLOCKED"})
            if time.monotonic() >= deadline:
                break
            time.sleep(1 if self.selection.transport == SQUASHFS else 0.25)
            response = self._call(operation)
        self._identity(response, {"RELEASED", "CANCELLED"})
        absent(self.selection.reservation, **({"transport": SQUASHFS} if self.selection.transport == SQUASHFS else {}))
        clear_handoff(self.selection.reservation, historical=True)
        self.journal.write(self.journal.state["phase"], mixed_reservation=None, mixed_native=None,
                           **({"mixed_native_transport": None} if journal_transport(self.journal.state) == SQUASHFS else {}))
        self.phase = "RETIRED"


def recover(client, journal, platform):
    """Retire an interrupted current-boot native reservation with exact identity."""
    from gaming_session import exited, clear_handoff
    fields = validate_fields(journal.state.get("mixed_native"))
    require(fields["reservation"] == journal.state.get("mixed_reservation")
            and journal.state.get("cloud_boot") == client.boot
            and journal.state.get("cloud_session") == client.session,
            "Native recovery does not match the journal", "NATIVE_RECOVERY_PENDING")
    exited(platform)
    transport = journal_transport(journal.state)
    response = client.call("reconcile", extensions=extensions(transport), **fields)
    require(response.get("version") == VERSION and response.get("result") in {"RELEASED", "CANCELLED"}
            and response.get("extensions") == extensions(transport)
            and response.get("boot") == client.boot and response.get("session") == client.session
            and all(response.get(k) == v for k,v in fields.items()), "Native recovery unconfirmed",
            "NATIVE_RECOVERY_PENDING")
    absent(fields["reservation"], **({"transport": SQUASHFS} if transport == SQUASHFS else {}))
    clear_handoff(fields["reservation"], historical=True)
    journal.write(journal.state["phase"], mixed_reservation=None, mixed_native=None,
                  **({"mixed_native_transport": None} if transport == SQUASHFS else {}))


def preferred(candidates):
    """Pure source priority for already admitted candidates (no state migration).

    Each tuple is (port_id, variant, source, backend_key); preserving the key
    keeps the existing USB Personal/state owner separate from logical identity.
    Multiple USB owners are ambiguous; never silently choose one.
    """
    rank = {"CLOUD": 0, "LOCAL": 1, "USB": 2}
    result = {}
    seen = set()
    for port_id, variant, source, key in candidates:
        identity = native_identity(port_id, variant)
        require(source in rank and isinstance(key, str) and bool(key), "Invalid native source")
        pair = identity, source
        require(pair not in seen, "Ambiguous native source")
        seen.add(pair)
        if identity not in result or rank[source] > rank[result[identity][0]]:
            result[identity] = (source, key)
    return result
