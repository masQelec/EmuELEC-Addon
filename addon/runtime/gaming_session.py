"""Root-owned bridge from an admitted frontend selection to the Cloud unit."""

import contextlib
import hashlib
import json
import os
import shutil
from pathlib import Path
import secrets
import socket
import stat
import struct
import subprocess
import tempfile
import time
from threading import Event, Thread

from gaming_mixed import Mixed
from gaming_v1 import ProtocolError, uuid_text
from path_trust import TrustedTree
from usb_persistence import frame
from cloud_pilot import CACHE_OBJECT
from gaming_catalog import frontend_view, image_index, publish_images
from cloud_game import HANDOFF, UNIT
from remote_content import FORMATS, open_remote, open_declared, snapshot as remote_snapshot
from direct_content import engine as direct_engine, OPTIONAL_CORES
from engines import LIBRETRO

FRONTEND_GROUP = "/system.slice/masqelec-retro-frontend.service"
GAME_GROUP = "/system.slice/" + UNIT


def connection(gateway, boot, session):
    client = Mixed(gateway.mixed, boot, session)
    client.direct_prepare = "prepare-resolves-direct" in gateway.features
    return client


def bind_property(source, target):
    """Quote one systemd BindReadOnlyPaths tuple, including game names with spaces."""
    pair = f"{source}:{target}:norbind"
    if any(char in pair for char in '\\\"\'\r\n\t'):
        raise ValueError("Nombre de recurso incompatible con el montaje aislado")
    pair = pair.replace("%", "%%")
    return ('--property=BindReadOnlyPaths="' + pair + '"' if ' ' in pair
            else '--property=BindReadOnlyPaths=' + pair)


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
    reservation = journal.state["mixed_reservation"]
    if not uuid_text(reservation):
        raise ProtocolError("El diario contiene una reserva Cloud inválida")
    exited(platform)
    response = client.call("reconcile", reservation=reservation)
    if response["result"] not in {"RELEASED", "CANCELLED"} and not (
            response["result"] == "BLOCKED" and response.get("reason") == "RESERVATION_UNKNOWN"):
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
    clear_handoff(reservation)
    journal.write(journal.state["phase"], mixed_reservation=None)


class Session:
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
        self.tokens = {token_for(pinned.library, system, game): (system, game)
                       for system, games in frontend_view(pinned)["systems"].items()
                       for game, row in games.items()
                       if system == "gba" and row["strategy"] == "LOCAL_PREPARATION"}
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
                self.artwork_paused.set()
                try:
                    success = self.play(platform, *self.tokens[request["token"]])
                finally:
                    self.artwork_paused.clear()
                with contextlib.suppress(OSError):
                    frame(stream, {"ok": success})

    def play(self, platform, system, game):
        if self.journal.state.get("mixed_reservation"):
            raise ProtocolError("Hay una reserva Cloud pendiente")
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
        self.journal.write("RUNNING", mixed_reservation=reservation)
        try:
            response = self.client.call("prepare", timeout=20, **selection)
            expected = self.client.prepared(response, selection)
            row = self.pinned.platforms.get(system, {}).get(game, {})
            if getattr(self.client, "direct_content", False) is True and (row.get("content_set") is True) != (len(expected) == 3):
                raise ProtocolError("Tipo de recurso distinto de la vista Cloud fijada")
            if (expected[1] is None) != self.remote:
                raise ProtocolError("Estrategia Cloud distinta de la negociada")
        except (ProtocolError, OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"EmuELEC: prepare Cloud rechazado: {error}", flush=True)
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
            self.cancel_pending(platform, reservation)
            return False
        source = self.client.offered(offer, selection, expected, CACHE_OBJECT.parent,
                                     row=self.pinned.platforms.get(system, {}).get(game))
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
        target = lane / source["entrypoint"] if direct else lane / (
            "content" + (source.suffix.lower() if self.remote else ".gba"))
        target.parent.mkdir(parents=True, exist_ok=True)
        if not direct:
            target.touch(mode=0o400, exist_ok=False)
        try:
            if direct:
                from contextlib import ExitStack
                with ExitStack() as stack:
                    binds, signed_files = [], []
                    for item in source["files"]:
                        fd = stack.enter_context(open_declared(item))
                        identity = remote_snapshot(fd)
                        destination = lane / item["path"]
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.touch(mode=0o400, exist_ok=False)
                        binds.append((Path(f"/proc/{os.getpid()}/fd/{fd}"), destination))
                        signed_files.append({**item, "identity": identity})
                    self.attach(platform, lane, binds[0][0], target, selection, expected,
                                direct={**source, "files": signed_files}, binds=binds)
            elif self.remote:
                with open_remote(source, system, expected[0], extended_format=extended_format) as fd:
                    self.attach(platform, lane, Path(f"/proc/{os.getpid()}/fd/{fd}"), target,
                                selection, expected, identity=remote_snapshot(fd))
            else:
                self.attach(platform, lane, source, target, selection, expected)
            while platform.unit_status(UNIT)[0] in {"active", "activating", "deactivating"}:
                platform.check_pvr()
                if platform.kodi_state() != "stopped" or platform.unit_status(
                        "masqelec-retro-frontend.service")[0] != "active":
                    raise ProtocolError("La interfaz terminó durante el juego Cloud")
                # Same supervision cadence as the USB/LOCAL frontend.
                time.sleep(1)
            exited(platform)
            success = platform.property(UNIT, "Result") == "success"
            if self.client.call("release", reservation=reservation)["result"] != "RELEASED":
                raise ProtocolError("Cloud aún conserva la reserva del juego")
        except (ProtocolError, OSError, ValueError, subprocess.SubprocessError) as error:
            # OFFERED cannot be cancelled. Preserve the journal for recovery
            # after Kodi restoration unless Cloud confirms a terminal release.
            detail = (error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
            print(f"EmuELEC: fallo durante ejecución Cloud: {detail[:2048] or error}", flush=True)
            stop_game(platform)
            status = self.client.call("status", reservation=reservation)
            if status["result"] == "RUNNING":
                if self.client.call("release", reservation=reservation)["result"] == "RELEASED":
                    clear(self.journal, reservation)
                    return False
            elif status["result"] == "RELEASED":
                clear(self.journal, reservation)
                return False
            raise
        finally:
            stop_game(platform)
        clear(self.journal, reservation)
        return success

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
            listener.settimeout(10)
            worker, _ = listener.accept()
            with worker:
                worker.settimeout(2)
                pid, _, _ = struct.unpack("3i", worker.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if (platform.unit_status(UNIT) != ("active", str(pid))
                        or pid not in platform.cgroup_pids(GAME_GROUP) or worker.recv(1) != b"V"):
                    raise ProtocolError("El consumidor del recurso no pertenece a la unidad de juego")
                running = self.client.call("attach", reservation=selection["reservation"])
                if self.client.prepared(running, selection, "RUNNING") != expected:
                    raise ProtocolError("Cloud acreditó una unidad con otro recurso")
                worker.sendall(b"R")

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
        with tempfile.NamedTemporaryFile(mode="w", dir=lane) as credential:
            json.dump(ticket, credential)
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
