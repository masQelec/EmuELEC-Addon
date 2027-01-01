"""Root-owned bridge from an admitted frontend selection to the Cloud unit."""

import contextlib
import hashlib
import json
import os
import shutil
from pathlib import Path
import secrets
import select
import socket
import stat
import struct
import subprocess
import tempfile
import time
from threading import Event, Thread

from gaming_mixed import Mixed
from gaming_v1 import ProtocolError, reason_code, uuid_text
from path_trust import TrustedTree
from usb_persistence import frame
from cloud_pilot import CACHE_OBJECT
from gaming_catalog import frontend_view, image_index, publish_images
from cloud_game import HANDOFF, UNIT
from remote_content import FORMATS, open_remote, open_declared, snapshot as remote_snapshot
from direct_content import engine as direct_engine, OPTIONAL_CORES, projected_path
from engines import LIBRETRO
import arcade_cache

FRONTEND_GROUP = "/system.slice/masqelec-retro-frontend.service"
GAME_GROUP = "/system.slice/" + UNIT


def game_running(platform, guard):
    """Batch read-only observations, never cache across a transition."""
    poll = getattr(type(platform), "session_poll", None)
    with poll(platform, game=True) if poll else contextlib.nullcontext():
        if platform.unit_status(UNIT)[0] not in {"active", "activating", "deactivating"}:
            return False
        guard()
        return True


def connection(gateway, boot, session):
    view_exchange = gateway.mixed_view if getattr(type(gateway), "mixed_view", None) else None
    running_exchange = gateway.mixed_running_status if getattr(type(gateway), "mixed_running_status", None) else None
    client = Mixed(gateway.mixed, boot, session, view_exchange=view_exchange, running_exchange=running_exchange)
    client.direct_prepare = "prepare-resolves-direct" in gateway.features
    return client


def bind_property(source, target):
    """Escape one systemd BindReadOnlyPaths tuple, including game names with spaces."""
    pair = f"{source}:{target}:norbind"
    if any(char in pair for char in '\\\"\'\r\n\t'):
        raise ValueError("Nombre de recurso incompatible con el montaje aislado")
    pair = pair.replace("%", "%%")
    return '--property=BindReadOnlyPaths=' + pair.replace(' ', r'\x20')


def accept_attachment(platform, listener, authorize, *, timeout=10):
    """Same worker gate for both ROM and candidate native attachments."""
    listener.settimeout(timeout)
    worker, _ = listener.accept()
    with worker:
        worker.settimeout(2)
        pid, _, _ = struct.unpack("3i", worker.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if (platform.unit_status(UNIT) != ("active", str(pid))
                or pid not in platform.cgroup_pids(GAME_GROUP) or worker.recv(1) != b"V"):
            raise ProtocolError("El consumidor del recurso no pertenece a la unidad de juego")
        authorize()
        worker.sendall(b"R")


def token_for(library, system, game):
    return hashlib.sha256(f"{library}:{system}:{game}".encode()).hexdigest()


def direct_installed(system, fmt, romset, content_set, records):
    core = direct_engine(system, fmt, romset, content_set=content_set)
    return (core is not None and (core not in OPTIONAL_CORES or
            "cores/" + LIBRETRO[core][0] + "_libretro.so" in records))


def exited(platform):
    if platform.unit_status(UNIT) not in {("inactive", "0"), ("failed", "0")}:
        raise ProtocolError("La unidad de juego no ha terminado")
    platform.verify_empty_cgroup(GAME_GROUP)


def stop_game(platform):
    if platform.unit_status(UNIT)[0] not in {"inactive", "failed"}:
        platform.call("systemctl", "stop", UNIT, timeout=20)
    exited(platform)


def recover(client, journal, platform):
    if journal.state.get("mixed_native") is not None:
        from native_mixed import recover as recover_native
        return recover_native(client, journal, platform)
    reservation = journal.state["mixed_reservation"]
    if not uuid_text(reservation):
        raise ProtocolError("El diario contiene una reserva Cloud inválida")
    exited(platform)
    cached = journal.state.get("mixed_cache") is True
    if cached:
        # Never discard an async reservation because a restarted provider
        # reports it unknown. The provider must attest terminal retirement.
        from path_trust import read_mounts
        if any(m.target == HANDOFF or m.target.is_relative_to(HANDOFF / reservation) for m in read_mounts()):
            raise PermissionError("Proyección arcade pendiente")
    response = client.call("reconcile", reservation=reservation)
    if response["result"] not in {"RELEASED", "CANCELLED"} and not (
            not cached and response["result"] == "BLOCKED" and response.get("reason") == "RESERVATION_UNKNOWN"):
        raise ProtocolError("La reserva Cloud sigue pendiente de recuperación")
    clear(journal, reservation)


def clear_handoff(reservation, *, historical=False):
    if not uuid_text(reservation):
        raise ProtocolError("Reserva Cloud inválida para limpieza")
    lane = HANDOFF / reservation
    from path_trust import read_mounts
    if historical:
        # Even absent lanes must not mask a mounted resource or symlinked parent.
        if any(m.target == HANDOFF or m.target.is_relative_to(lane) for m in read_mounts()):
            raise PermissionError("Montaje Cloud todavía activo en el traspaso")
        try:
            parent = HANDOFF.lstat()
        except FileNotFoundError:
            return
        if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0
                or stat.S_IMODE(parent.st_mode) != 0o755):
            raise PermissionError("Directorio de traspaso Cloud no verificable")
    try:
        info = lane.lstat()
    except FileNotFoundError:
        pass
    else:
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) != 0o755):
            raise PermissionError("Directorio de sesión Cloud no verificable")
        # No worker remains alive when recovery/clear is called. Refuse any
        # unexpected mount under the lane before removing staged placeholders.
        if any(m.target.is_relative_to(lane) for m in read_mounts()):
            raise PermissionError("Montaje Cloud todavía activo en el traspaso")
        shutil.rmtree(lane)


def clear(journal, reservation):
    clear_handoff(reservation, **({"historical": True} if journal.state.get("mixed_cache") is True else {}))
    journal.write(journal.state["phase"], mixed_reservation=None,
                  **({"mixed_cache": False} if journal.state.get("mixed_cache") is True else {}))


class Session:
    native_transport = "native-squashfs/1"
    def __init__(self, client, pinned, journal, *, navigation=None, engine_records=None):
        self.client = client
        self.pinned = pinned
        self.journal = journal
        self.navigation = navigation
        if engine_records is None:
            try:
                engine_records = json.loads(
                    (Path(__file__).absolute().parents[1] / "engines.json").read_bytes()
                )["sha256"]
            except (OSError, ValueError, KeyError, TypeError):
                engine_records = {}
        self.engine_records = engine_records
        self.remote = (navigation is not None and "REMOTE_READ" in client.preparation
                       and navigation.library == pinned.library
                       and navigation.generation == pinned.generation)
        if "REMOTE_READ" in client.preparation and not self.remote:
            raise ProtocolError("Generación de navegación y admisión Cloud distinta")
        if (navigation is not None and not getattr(navigation, "offline_cache", False)
                and navigation.library == pinned.library and navigation.generation == pinned.generation):
            # Only the fresh session pin observes storage; navigation status
            # and changes certify catalogue metadata, never launch rights.
            navigation.storage = pinned.storage
        self.tokens = {}
        if navigation is None:
            # Only GBA uses the legacy local-preparation bridge. Avoid
            # constructing metadata for every unrelated system.
            from gaming_catalog import xml_text
            from library import IDENTITY
            self.tokens = {token_for(pinned.library, "gba", game): ("gba", game)
                           for game, row in pinned.platforms.get("gba", {}).items()
                           if row["strategy"] == "LOCAL_PREPARATION"
                           and IDENTITY.fullmatch(game)
                           and xml_text(row["metadata"]["title"], 256)}
        if navigation is not None and getattr(client, "direct_content", False) is True:
            self.tokens = {token_for(navigation.library, row["platform"], game): (row["platform"], game)
                           for game, row in navigation.games.items()
                           if (self.remote and pinned.platforms.get(row["platform"], {}).get(game, {}).get("format")
                               == row["format"] and
                               pinned.platforms[row["platform"]][game].get("availability") == "UNVERIFIED"
                               and pinned.platforms[row["platform"]][game].get("strategy") == "REMOTE_READ"
                               and direct_installed(
                                   row["platform"], row["format"],
                                   pinned.platforms[row["platform"]][game].get("romset"),
                                   pinned.platforms[row["platform"]][game].get("content_set") is True,
                                   self.engine_records))}
        elif navigation is not None:
            self.tokens = {token_for(navigation.library, row["platform"], game): (row["platform"], game)
                           for game, row in navigation.games.items()
                           if ((row["format"] in FORMATS.get(row["platform"], ())
                                and pinned.platforms.get(row["platform"], {}).get(game, {}).get("strategy") == "REMOTE_READ"
                                and pinned.platforms.get(row["platform"], {}).get(game, {}).get("availability") == "UNVERIFIED") if self.remote else
                               row["platform"] == "gba" and row["format"] == "gba")}
        self.secret = secrets.token_hex(32)
        self.listener = None
        self.artwork_paused = Event()

    @staticmethod
    def native_launch_guard(platform):
        pilot = getattr(platform, "download_pilot", None)
        return pilot is None or (not pilot.finished and pilot.bridge_used
                                 and pilot.owner.admission.phase == "GAME")

    def stage_native(self, platform):
        """Publish a selection request, not a Cloud grant or reservation.

        The signed metadata and ordinary view already exist. Obtain the
        expensive explicit native view only if no preferred local copy works.
        """
        from native_registry import native_identity
        from native_runtime import RECEIPT
        navigation = self.navigation
        catalog = getattr(navigation, "authenticated_native", None)
        binding = getattr(navigation, "native_binding", None)
        if (not self.remote or not self.pinned.direct
                or not getattr(self.client, "direct_content", False)
                or catalog is None or binding is None
                or binding[1] != (catalog.port_id, catalog.variant)
                or self.client.clock() >= self.pinned.expires_at
                or not (platform.root / RECEIPT).is_file()
                or not catalog.supported_target((platform.root / "platform.txt").read_text().strip())):
            return False
        token = hashlib.sha256(native_identity(*binding[1]).encode()).hexdigest()
        self.tokens[token] = ("ports", binding[0])
        self.native_catalog = catalog
        self.native_guard = lambda: self.native_launch_guard(platform)
        navigation.native_pending = binding[0]
        navigation.native_request_live = lambda: self.client.clock() < self.pinned.expires_at
        print("R32 NATIVE_ADMISSION=DEFERRED", flush=True)
        return True

    def admit_native(self, platform, available, credential):
        """Admit explicit G8C independently of removable save storage."""
        from native_mixed import explicit_view, Selection
        from native_session import CloudNativeSession
        navigation = self.navigation
        catalog = getattr(navigation, "authenticated_native", None)
        if not self.remote or catalog is None:
            print("R26 NATIVE_ADMISSION=HOLD reason=" +
                  ("ORDINARY_REMOTE_NOT_ADMITTED" if not self.remote else "NATIVE_CATALOG_UNAVAILABLE"),
                  flush=True)
            return False
        target = (platform.root / "platform.txt").read_text().strip()
        if not catalog.supported_target(target):
            print("R26 NATIVE_ADMISSION=HOLD reason=TARGET_NOT_REGISTERED", flush=True)
            return False

        def guard():
            return self.native_launch_guard(platform)

        pinned = explicit_view(self.client, self.pinned, catalog, navigation, target, self.native_transport)
        if pinned is None:
            return False
        selection = Selection.bind(catalog, navigation, pinned, target, self.client.clock(), self.native_transport)
        try:
            runtime = getattr(platform, "native_runtime_snapshot", None)
            options = {"verified_runtime": runtime} if runtime is not None else {}
            candidate = CloudNativeSession.discover_candidate(platform.root, self.client, self.journal,
                             selection, admission_guard=guard, enabled=True, **options)
        except (OSError, ValueError, RuntimeError) as error:
            from native_session import NativeCloudEngineDenied
            code = reason_code({"reason": getattr(error, "code", None)}, type(error).__name__)
            suffix = " sha256=" + error.digest if isinstance(error, NativeCloudEngineDenied) else ""
            print("R26 NATIVE_RUNTIME=HOLD reason=" + code + suffix, flush=True)
            raise
        if candidate is None:
            print("R26 NATIVE_ADMISSION=HOLD reason=NATIVE_RUNTIME_UNAVAILABLE", flush=True)
            return False
        self.native_pinned = pinned
        self.native_candidate = candidate
        self.native_catalog = catalog
        self.native_guard = guard
        token = hashlib.sha256(selection.identity.encode()).hexdigest()
        self.tokens[token] = ("ports", selection.game)
        navigation.native_admitted = selection.game
        navigation.native_pending = None
        navigation.native_owner_live = lambda: self.client.clock() < pinned.expires_at
        # USB priority remains with the admitted content. LOCAL uses internal state.
        from native_session import NativeSession
        if getattr(platform, "native_session", None) is None:
            local = NativeSession.discover(platform.root, **options)
            if local is not None and local.variant == catalog.variant:
                platform.native_session = local
        print("R26 NATIVE_ADMISSION=PASS game=" + selection.game, flush=True)
        return True

    def _play_preferred_native(self, platform, *, report, cancelled):
        from native_session import NativeSession
        from path_trust import TrustedTree
        local = getattr(platform, "native_session", None)
        if local is not None and local.variant == self.native_catalog.variant:
            try:
                if isinstance(local.content, TrustedTree) and local.content.immutable_content(local.content_snapshot):
                    # Full validation remains in the projection before motor start.
                    local.content.verify_content_root(local.content_snapshot)
                else:
                    local.content.verify(local.content_snapshot)
            except (OSError, ValueError, RuntimeError):
                pass
            else:
                return local.play(platform, self.native_catalog.port_id, local.variant,
                                  report=report, cancelled=cancelled)
            if local.usb_source is not None and self.native_guard():
                runtime = getattr(platform, "native_runtime_snapshot", None)
                options = {"verified_runtime": runtime} if runtime is not None else {}
                fallback = NativeSession.discover(platform.root, **options)
                if fallback is not None and fallback.variant == local.variant:
                    return fallback.play(platform, self.native_catalog.port_id, fallback.variant,
                                         report=report, cancelled=cancelled)
        return None

    def play_native(self, platform, game, *, report, cancelled):
        from native_mixed import Selection
        from native_session import CloudNativeSession
        pending = getattr(self.navigation, "native_pending", None) == game
        if not pending and (not hasattr(self, "native_candidate") or self.navigation.native_admitted != game):
            return False
        # Always prefer a usable USB/LOCAL copy without waiting for Cloud.
        local_result = self._play_preferred_native(platform, report=report, cancelled=cancelled)
        if local_result is not None:
            return local_result
        if pending:
            if cancelled() or not self.native_guard():
                return False
            report("PREPARING_CLOUD")
            try:
                if not self.admit_native(platform, (), None):
                    report("FAILED")
                    return False
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                print("R32 NATIVE_ADMISSION=HOLD reason=" + type(error).__name__, flush=True)
                report("FAILED")
                return False
            if cancelled():
                report("CANCELLING")
                return False
            # The first candidate has a fresh reservation identity; use once,
            # then construct fresh identities on subsequent selections.
            local_result = self._play_preferred_native(platform, report=report, cancelled=cancelled)
            if local_result is not None:
                return local_result
            return self.native_candidate.play_candidate(platform, report=report, cancelled=cancelled)
        selection = Selection.bind(self.native_catalog, self.navigation, self.native_pinned,
                    (platform.root / "platform.txt").read_text().strip(), self.client.clock(), self.native_transport)
        runtime = getattr(platform, "native_runtime_snapshot", None)
        options = {"verified_runtime": runtime} if runtime is not None else {}
        candidate = CloudNativeSession.discover_candidate(platform.root, self.client, self.journal,
                       selection, admission_guard=self.native_guard, enabled=True, **options)
        if candidate is None:
            return False
        return candidate.play_candidate(platform, report=report, cancelled=cancelled)

    @contextlib.contextmanager
    def projection(self):
        if self.navigation is not None:
            with self.navigation.projection(can_resolve=True, remote=self.remote, allowed=set(self.tokens) if self.remote else None,
                                            paused=self.artwork_paused, pinned=self.pinned) as catalog:
                yield catalog
            return
        with tempfile.TemporaryDirectory(prefix="masqelec-cloud-view-", dir="/run") as temporary:
            directory = Path(temporary)
            directory.chmod(0o755)
            images, assets = image_index(self.pinned, directory)
            catalog = directory / "catalog.json"
            catalog.write_text(json.dumps(frontend_view(self.pinned, images), ensure_ascii=False))
            catalog.chmod(0o444)
            done = Event()
            worker = Thread(target=publish_images, args=(self.client, assets, done, self.artwork_paused), daemon=True)
            worker.start()
            try:
                yield str(catalog)
            finally:
                done.set()
                worker.join(timeout=4)

    @contextlib.contextmanager
    def socket(self):
        endpoint = Path("/run") / ("masqelec-mixed-" + secrets.token_hex(8))
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(endpoint))
            try:
                endpoint.chmod(0o666)
                listener.listen(1)
                listener.setblocking(False)
                self.listener = listener
                yield {"socket": str(endpoint), "secret": self.secret}
            finally:
                self.listener = None
                endpoint.unlink(missing_ok=True)

    def poll(self, platform):
        try:
            peer, _ = self.listener.accept()
        except BlockingIOError:
            return
        with peer:
            peer.settimeout(1)
            pid, _, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if pid not in platform.cgroup_pids(FRONTEND_GROUP):
                return
            with peer.makefile("rwb") as stream:
                try:
                    request = frame(stream)
                except (OSError, ValueError):
                    return
                if (not isinstance(request, dict) or set(request) != {"token", "secret"}
                        or not isinstance(request["secret"], str)
                        or not secrets.compare_digest(request["secret"], self.secret)
                        or not isinstance(request["token"], str) or request["token"] not in self.tokens):
                    return
                pilot = getattr(platform,"download_pilot",None)
                if pilot is not None:
                    try:
                        pilot.bridge(pid,request["token"])
                    except (OSError, ValueError, RuntimeError):
                        frame(stream,{"ok":False})
                        return
                def report(phase, progress=None):
                    # Synchronize the graphics handoff. The frontend must
                    # acknowledge that its framebuffer descriptor is closed
                    # before we check graphics ownership or start RetroArch.
                    barrier = phase in {"HANDOFF", "LAUNCHING"}
                    try:
                        frame(stream, {"phase": phase, "progress": progress})
                        if barrier:
                            deadline = time.monotonic() + 5
                            while time.monotonic() < deadline:
                                ready = select.select([peer], [], [], max(0, deadline - time.monotonic()))[0]
                                if not ready:
                                    break
                                value = peer.recv(1, socket.MSG_DONTWAIT)
                                if value == b"A":
                                    return
                                if value != b"C":
                                    break
                            raise ProtocolError("Frontend no confirmó la entrega gráfica arcade")
                    except OSError:
                        if barrier:
                            raise ProtocolError("Frontend no confirmó la entrega gráfica arcade")

                def cancelled():
                    if select.select([peer], [], [], 0)[0]:
                        return peer.recv(1, socket.MSG_DONTWAIT) in (b"C", b"")
                    return False

                self.artwork_paused.set()
                try:
                    success = self.play(platform, *self.tokens[request["token"]],
                                        report=report, cancelled=cancelled)
                finally:
                    self.artwork_paused.clear()
                with contextlib.suppress(OSError):
                    frame(stream, {"ok": success})

    def check_preparing(self, platform):
        platform.check_pvr()
        if (platform.kodi_state() != "stopped" or
                platform.unit_status("masqelec-retro-frontend.service")[0] != "active"):
            raise ProtocolError("La interfaz terminó durante la preparación Cloud")

    def arcade_prepare(self, platform, selection, report, cancelled):
        """One reservation, bounded status polling; an unknown outcome is not terminal."""
        client = self.client
        reservation = selection["reservation"]
        deadline = client.clock() + arcade_cache.LIMITS["prepare_timeout_seconds"]
        cancel_deadline = None
        cancelling = False
        candidate_digest = None
        operation = "prepare"
        attempted = False
        self.check_preparing(platform)
        platform.verify_graphics_released()
        report("VALIDATING")
        while True:
            self.check_preparing(platform)
            now = client.clock()
            if not cancelling and (now >= deadline or cancelled()):
                if not attempted:
                    # No PREPARE was ever dispatched; only the local journal exists.
                    exited(platform)
                    clear(self.journal, reservation)
                    return None
                cancelling = True
                cancel_deadline = now + arcade_cache.LIMITS["prepare_stall_seconds"]
                operation = "cancel"
                report("CANCELLING")
            if cancelling and (cancel_deadline is None or now >= cancel_deadline):
                raise ProtocolError("Cancelación arcade pendiente", code="RECONCILE_REQUIRED")
            # No mutating replays on lost replies. STATUS uses the same reservation.
            fields = selection if operation == "prepare" else {"reservation": reservation}
            try:
                attempted = True
                reply = client.call(operation, **fields)
            except ProtocolError as error:
                if error.code not in {"IPC_UNCERTAIN", "DISPATCH_UNCERTAIN", "RESPONSE_LIMIT",
                                       "CONTROLLER_UNAVAILABLE", "BUSY_NOT_DISPATCHED"}:
                    raise
                if error.code != "BUSY_NOT_DISPATCHED":
                    operation = "status"
                time.sleep(1)
                continue
            result = reply.get("result")
            if result in {"PREPARING", "CANCELLING"}:
                progress = client.progress(reply, selection, expected_digest=candidate_digest)
                if result == "CANCELLING" and not cancelling:
                    cancelling = True
                    cancel_deadline = now + arcade_cache.LIMITS["prepare_stall_seconds"]
                report("CANCELLING" if cancelling else progress["phase"], progress)
                operation = "cancel" if cancelling and result == "PREPARING" else "status"
            elif result == "PREPARED":
                expected = client.prepared(reply, selection)
                if len(expected) != 4 or (candidate_digest is not None and expected[3] != candidate_digest):
                    raise ProtocolError("PREPARED arcade sin caché o digest cambiado")
                candidate_digest = expected[3]
                if not cancelling and client.clock() < deadline and not cancelled():
                    return reply
                if not cancelling:
                    cancelling = True
                    cancel_deadline = client.clock() + arcade_cache.LIMITS["prepare_stall_seconds"]
                    report("CANCELLING")
                operation = "cancel"
            elif result == "FAILED":
                client.verify_identity(reply, selection)
                if not isinstance(reply.get("reason"), str) or not reply["reason"]:
                    raise ProtocolError("Fallo arcade no acreditado")
                report(reply["reason"] if reply["reason"] in {
                    "CACHE_ENOSPC", "CACHE_INTEGRITY_FAILED", "CACHE_PREPARATION_TIMEOUT",
                    "CACHE_IO_FAILED"} else "FAILED")
                exited(platform)
                clear(self.journal, reservation)
                return None
            elif result == "CANCELLED":
                # RC17's authenticated ordinary terminal response is only
                # {version,result}; the request binds boot/session/reservation.
                # RC18 may enrich it, but conflicting identity never retires.
                identities = {**selection, "boot": client.boot, "session": client.session}
                if any(key in reply and reply[key] != value for key, value in identities.items()):
                    raise ProtocolError("Cancelación arcade de otra selección")
                exited(platform)
                clear(self.journal, reservation)
                return None
            elif result == "EXPIRED":
                if not cancelling:
                    cancelling = True
                    cancel_deadline = now + arcade_cache.LIMITS["prepare_stall_seconds"]
                    report("CANCELLING")
                operation = "cancel"
            elif result == "BLOCKED" and reply.get("reason") == "BUSY":
                # BUSY is retryable; never generate a new reservation.
                pass
            elif result == "BLOCKED" and operation == "prepare":
                # An explicit rejection still requires a terminal cancellation.
                report("FAILED")
                cancelling = True
                cancel_deadline = now + arcade_cache.LIMITS["prepare_stall_seconds"]
                operation = "cancel"
            else:
                raise ProtocolError("Estado arcade incierto: reconciliación obligatoria",
                                    code="RECONCILE_REQUIRED")
            time.sleep(arcade_cache.LIMITS["status_poll_ms"] / 1000)

    def play(self, platform, system, game, *, report=lambda *_: None, cancelled=lambda: False):
        if self.journal.state.get("mixed_reservation"):
            raise ProtocolError("Hay una reserva Cloud pendiente")
        if system == "ports":
            return self.play_native(platform, game, report=report, cancelled=cancelled)
        if system not in (set(FORMATS) | set(self.pinned.platforms) if self.remote else {"gba"}):
            return False
        try:
            if (self.navigation is not None and
                    not (self.remote and getattr(self.client, "direct_prepare", False))):
                game = self.navigation.resolve(self.client, self.pinned, system, game)
                if game is None:
                    print("EmuELEC: Cloud rechazó resolve", flush=True)
                    return False
            selection = self.pinned.selection(system, game, self.client.clock())
        except (ProtocolError, OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"EmuELEC: selección Cloud rechazada: {error}", flush=True)
            return False
        # A failed transient must be unloaded before a second launch. The
        # supervisor lock is held, and the previous reservation is already clear.
        platform.retire_game_unit()
        reservation = selection["reservation"]
        is_cached = getattr(self.client, "arcade_cache", False) is True and system in arcade_cache.ARCADE
        self.journal.write("RUNNING", mixed_reservation=reservation,
                           **({"mixed_cache": True} if is_cached else {}))
        if is_cached:
            print(f"R20 RESERVATION reservation={reservation} monotonic={time.monotonic():.3f}", flush=True)
        try:
            if is_cached:
                response = self.arcade_prepare(platform, selection, report, cancelled)
                if response is None:
                    return False
                print(f"R20 PREPARED reservation={reservation} monotonic={time.monotonic():.3f}", flush=True)
            else:
                report("PREPARING_CLOUD")
                response = self.client.call("prepare", timeout=20, **selection)
            expected = self.client.prepared(response, selection)
            row = self.pinned.platforms.get(system, {}).get(game, {})
            if getattr(self.client, "direct_content", False) is True and (row.get("content_set") is True) != (len(expected) in (3, 4)):
                raise ProtocolError("Tipo de recurso distinto de la vista Cloud fijada")
            if (expected[1] is None) != self.remote:
                raise ProtocolError("Estrategia Cloud distinta de la negociada")
            report("HANDOFF")
        except (ProtocolError, OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"EmuELEC: prepare Cloud rechazado: {error}", flush=True)
            if is_cached:
                # The asynchronous worker may still be active. Never infer
                # terminal state or attempt a legacy cancel on uncertain IPC.
                raise ProtocolError("PREPARE arcade incierto: reconciliación obligatoria",
                                    code="RECONCILE_REQUIRED") from error
            if isinstance(error, ProtocolError) and error.code in {
                    "IPC_UNCERTAIN", "DISPATCH_UNCERTAIN", "RESPONSE_LIMIT"}:
                # Prepare may have persisted. Keep the original reservation in
                # the durable journal; never infer that cancellation succeeded.
                raise ProtocolError("PREPARE incierto: reconciliación obligatoria",
                                    code="RECONCILE_REQUIRED") from error
            self.cancel_pending(platform, reservation)
            return False
        platform.check_pvr()
        if platform.kodi_state() != "stopped" or platform.unit_status(
                "masqelec-retro-frontend.service")[0] != "active":
            raise ProtocolError("La interfaz terminó durante la preparación Cloud")
        platform.verify_graphics_released()
        exited(platform)
        offer = self.client.call("handoff", reservation=reservation)
        if offer["result"] == "BLOCKED":
            print(f"EmuELEC: handoff Cloud rechazado: {offer.get('reason', 'BLOCKED')}", flush=True)
            if is_cached:
                raise ProtocolError("HANDOFF arcade pendiente de reconciliación", code="RECONCILE_REQUIRED")
            self.cancel_pending(platform, reservation)
            return False
        source = self.client.offered(offer, selection, expected, CACHE_OBJECT.parent,
                                     row=self.pinned.platforms.get(system, {}).get(game))
        if is_cached:
            print(f"R20 HANDOFF reservation={reservation} monotonic={time.monotonic():.3f}", flush=True)
        extended_format = (row["format"] if self.remote and not isinstance(source, dict)
                           and getattr(self.client, "direct_content", False) is True else None)
        if not self.remote:
            snapshot = TrustedTree(source.parent, (source.name,)).verify()
            if stat.S_IMODE(snapshot[source][2]) != 0o444 or stat.S_IMODE(snapshot[source.parent][2]) != 0o700:
                raise PermissionError("Objeto Cloud fuera de la caché privada autorizada")
        HANDOFF.mkdir(mode=0o755, exist_ok=True)
        info = HANDOFF.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o755:
            raise PermissionError("Directorio de traspaso Cloud no verificado")
        lane = HANDOFF / reservation
        lane.mkdir(mode=0o755)
        direct = isinstance(source, dict) and "content_digest" in source
        target = projected_path(lane, system, source["entrypoint"], "primary") if direct else lane / (
            "content" + (source.suffix.lower() if self.remote else ".gba"))
        target.parent.mkdir(parents=True, exist_ok=True)
        if not direct:
            target.touch(mode=0o400, exist_ok=False)
        try:
            if direct:
                from contextlib import ExitStack
                with ExitStack() as stack:
                    binds, signed_files = [], []
                    report("VERIFYING_LOCAL" if is_cached else "VERIFYING_CONTENT")
                    for item in source["files"]:
                        if "backing" in item:
                            fd = stack.enter_context(arcade_cache.open_cached(item,
                                check=lambda: self.check_preparing(platform)))
                        else:
                            fd = stack.enter_context(open_declared(item))
                        identity = remote_snapshot(fd)
                        destination = projected_path(lane, system, item["path"], item["kind"])
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.touch(mode=0o400, exist_ok=False)
                        binds.append((Path(f"/proc/{os.getpid()}/fd/{fd}"), destination))
                        signed_files.append({**item, "identity": identity})
                    report("LAUNCHING")
                    platform.verify_graphics_released()
                    self.attach(platform, lane, binds[0][0], target, selection, expected,
                                direct={**source, "files": signed_files}, binds=binds)
            elif self.remote:
                report("VERIFYING_CONTENT")
                with open_remote(source, system, expected[0], extended_format=extended_format) as fd:
                    report("LAUNCHING")
                    platform.verify_graphics_released()
                    self.attach(platform, lane, Path(f"/proc/{os.getpid()}/fd/{fd}"), target,
                                selection, expected, identity=remote_snapshot(fd))
            else:
                report("LAUNCHING")
                platform.verify_graphics_released()
                self.attach(platform, lane, source, target, selection, expected)
            def running_guard():
                platform.check_pvr()
                if platform.kodi_state() != "stopped" or platform.unit_status(
                        "masqelec-retro-frontend.service")[0] != "active":
                    raise ProtocolError("La interfaz terminó durante el juego Cloud")

            while game_running(platform, running_guard):
                time.sleep(1)
            exited(platform)
            success = platform.property(UNIT, "Result") == "success"
            # Progress is cosmetic: only paint after the game cgroup and all
            # graphics owners are gone; never make cleanup depend on drawing.
            if success:
                self.return_phase(platform, report, "RELEASING_GAME")
            if is_cached:
                # The game mount namespace must be gone before requesting pin
                # release. Keep the durable reservation until Cloud confirms.
                from path_trust import read_mounts
                if any(m.target == HANDOFF or m.target.is_relative_to(lane) for m in read_mounts()):
                    raise PermissionError("Proyección arcade todavía activa")
            if self.client.call("release", reservation=reservation)["result"] != "RELEASED":
                raise ProtocolError("Cloud aún conserva la reserva del juego")
        except (ProtocolError, OSError, ValueError, subprocess.SubprocessError) as error:
            # OFFERED cannot be cancelled. Preserve the journal for recovery
            # after Kodi restoration unless Cloud confirms a terminal release.
            detail = (error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
            print(f"EmuELEC: fallo durante ejecución Cloud: {detail[:2048] or error}", flush=True)
            stop_game(platform)
            if is_cached:
                report("FAILED")
                raise ProtocolError("Ejecución arcade pendiente de reconciliación",
                                    code="RECONCILE_REQUIRED") from error
            status = self.client.call("status", reservation=reservation)
            if status["result"] == "RUNNING":
                if self.client.call("release", reservation=reservation)["result"] == "RELEASED":
                    clear(self.journal, reservation)
                    return False
            elif status["result"] == "RELEASED":
                clear(self.journal, reservation)
                return False
            elif status["result"] == "OFFERED":
                # A failed namespace setup can leave an offer without an
                # attached worker. Reconcile only after proving local exit.
                exited(platform)
                from path_trust import read_mounts
                if any(m.target == HANDOFF or m.target.is_relative_to(lane) for m in read_mounts()):
                    raise PermissionError("Proyección Cloud todavía activa")
                retired = self.client.call("reconcile", reservation=reservation)
                if retired["result"] in {"RELEASED", "CANCELLED"}:
                    clear(self.journal, reservation)
                    report("FAILED")
                    return False
            raise
        finally:
            stop_game(platform)
        clear(self.journal, reservation)
        self.return_phase(platform, report, "RESTORING_CATALOG" if success else "FAILED")
        return success

    def return_phase(self, platform, report, phase):
        try:
            self.check_preparing(platform)
            exited(platform)
            platform.verify_graphics_released()
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            print(f"EmuELEC: transición gráfica de retorno omitida: {error}", flush=True)
            return
        report(phase)

    def cancel_pending(self, platform, reservation):
        # A failed exchange is not proof that the provider never reserved.
        exited(platform)
        cancelled = self.client.call("cancel", reservation=reservation)
        if cancelled["result"] != "CANCELLED" and not (
                cancelled["result"] == "BLOCKED" and cancelled.get("reason") == "RESERVATION_UNKNOWN"):
            raise ProtocolError("Reserva Cloud pendiente: recuperación obligatoria")
        clear(self.journal, reservation)

    def attach(self, platform, lane, source, target, selection, expected, *, identity=None,
               direct=None, binds=None):
        with socket.socket(socket.AF_UNIX) as listener:
            path = lane / "attachment"
            listener.bind(str(path))
            path.chmod(0o666)
            listener.listen(1)
            self.start(platform, lane, source, target, selection, expected,
                       identity=identity, direct=direct, binds=binds)
            def authorize():
                running = self.client.call("attach", reservation=selection["reservation"])
                if self.client.prepared(running, selection, "RUNNING") != expected:
                    raise ProtocolError("Cloud acreditó una unidad con otro recurso")
            accept_attachment(platform, listener, authorize)

    def start(self, platform, lane, source, target, selection, expected, *, identity=None,
              direct=None, binds=None):
        ticket = {**selection, "boot": self.client.boot, "bytes": expected[0], "sha256": expected[1]}
        if identity is not None:
            ticket.update(strategy="REMOTE_READ", identity=identity, extension=target.suffix)
            if getattr(self.client, "direct_content", False) is True:
                ticket["extended_format"] = self.pinned.platforms[selection["system"]][selection["game"]]["format"]
        if direct is not None:
            ticket.update(strategy="DIRECT_CONTENT", content_set=True,
                          content_digest=expected[2], entrypoint=direct["entrypoint"],
                          romset=direct["romset"], files=direct["files"])
            if len(expected) == 4:
                ticket["cache_digest"] = expected[3]
                ticket["session"] = self.client.session
        with tempfile.NamedTemporaryFile(mode="w", dir=lane) as credential:
            encoded = json.dumps(ticket, ensure_ascii=False, separators=(",", ":")).encode()
            if len(encoded) > 65536:
                raise ProtocolError("Credencial arcade excede el presupuesto IPC")
            credential.write(encoded.decode())
            credential.flush()
            platform.call("/usr/bin/systemd-run", f"--unit={UNIT}", *platform.runtime_options(cloud_pilot=True, mixed_game=True),
                          *(f"--property=DeviceAllow=/dev/fb{index} rw" for index in (1, 2, 3)),
                          "--property=BindsTo=masqelec-retro-supervisor.service masqelec-retro-frontend.service",
                          "--property=After=masqelec-retro-supervisor.service masqelec-retro-frontend.service",
                          "--property=StandardOutput=journal", "--property=StandardError=journal",
                          *(bind_property(src, dst) for src, dst in
                            (binds if binds is not None else [(source, target)])),
                          f"--property=LoadCredential=mixed-game:{credential.name}",
                          str(platform.root / "runtime/seccomp-launch"), "--frontend-diagnostic")
