# SPDX-License-Identifier: GPL-2.0-or-later
"""Bind the R29 owner to the existing supervisor/USB broker lifecycle.

MASTER pilot only, explicitly armed outside the sandbox. Never trust a
frontend claim that the renderer or a game has exited.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import stat
from threading import RLock
import time

from download_queue import Context
from download_storage import live_inventory
from path_trust import TrustedTree
from profile_storage import PROFILE_PARENT, private_parent
from usb_persistence import frame

PILOT = PROFILE_PARENT / "r29-master-pilot"
PILOT_VALUE = b"R29-MASTER-PILOT/1\n"
UNIT = "masqelec-retro-frontend.service"
FRONTEND_GROUP = "/system.slice/" + UNIT
TOKEN = re.compile(r"[0-9a-f]{64}")
IDENTITY = re.compile(r"[0-9a-f]{32}")
CATALOG = Context("CATALOG", True, True)
TRANSITION = Context("TRANSITION", True, False)


def armed(path=PILOT):
    if not os.path.lexists(path):
        return False
    with TrustedTree(path.parent, (path.name,)).open():
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                    or stream.read(len(PILOT_VALUE)+1) != PILOT_VALUE):
                raise PermissionError("Invalid MASTER download pilot marker")
    return True


def process_stamp(platform, pid):
    """Linux starttime disambiguates reused PIDs within one boot."""
    raw = (platform.proc / str(pid) / "stat").read_text()
    return pid, int(raw.rsplit(")", 1)[1].split()[19])


class Lifecycle:
    def __init__(self, platform, journal):
        self.platform, self.journal = platform, journal
        self._ready_stamp = None

    def game_exited(self):
        from gaming_session import exited
        try:
            exited(self.platform)
            return self.journal.state.get("mixed_reservation") is None
        except (OSError, ValueError, RuntimeError):
            return False

    def renderer(self):
        """One live verified executable inside the frontend unit, or None."""
        platform = self.platform
        found = []
        for pid in platform.cgroup_pids(FRONTEND_GROUP):
            process = platform.proc / str(pid)
            try:
                if (process / "exe").samefile(platform.root / "bin/emulationstation"):
                    found.append(process_stamp(platform, pid))
            except FileNotFoundError:
                continue
        if len(found) > 1:
            raise PermissionError("Multiple frontend renderers")
        return found[0] if found else None

    def ready(self):
        renderer = self.renderer()
        if renderer is None:
            return None
        if renderer == self._ready_stamp:
            return renderer
        pid, ticks = renderer
        result = self.platform.call("journalctl", "-b", "-u", UNIT, "_PID=" + str(pid),
                                    "-n", "200", "-o", "json", "--no-pager", timeout=5)
        for line in result.stdout.splitlines():
            row = json.loads(line)
            if (row.get("MESSAGE") == "R27 VISUAL ES_MENU_RENDER"
                    and int(row["__MONOTONIC_TIMESTAMP"]) * os.sysconf("SC_CLK_TCK")
                    >= ticks * 1_000_000 and self.renderer() == renderer):
                self._ready_stamp = renderer
                return renderer
        return None

    def frontend_ready(self):
        return self.ready() is not None

    def peer(self, pid, *, launch=False, library=False):
        if pid not in self.platform.cgroup_pids(FRONTEND_GROUP):
            raise PermissionError("Download peer outside frontend")
        stamp = process_stamp(self.platform, pid)
        if launch or library:
            process = self.platform.proc / str(pid)
            args = (process / "cmdline").read_bytes().split(b"\0")
            expected = os.fsencode(self.platform.root / "runtime/dispatcher.py")
            common = len(args) >= 5 and args[:3] == [b"/usr/bin/python3", b"-IB", expected]
            running = (len(args) == 6 and args[3] == b"run"
                       and args[4].endswith(b"/r09-a6-pilot-handoff") and args[5] == b"")
            maintenance = len(args) == 5 and args[3] in {b"prepare", b"commit"} and args[4] == b""
            if not common or not (running if launch else running or maintenance):
                raise PermissionError("Peer is not admitted dispatcher")
            if self.renderer() is not None:
                raise PermissionError("Frontend renderer has not exited")
        return stamp


class Pilot:
    """Same owner for catalogue actions, launch claims and all game origins."""
    def __init__(self, owner, lifecycle, navigation, observe):
        self.owner, self.life, self.navigation, self.observe = owner, lifecycle, navigation, observe
        self.lock = RLock()
        self.renderer = None
        self.claim = None
        self.pending = None
        self.bridge_used = False
        self.finished = False
        self.live_sources = None
        self.live_cache = {}
        self.live_cursor = 0
        self.live_closed = False
        from gaming_session import token_for
        self.tokens = {token_for(navigation.library, row["platform"], game): (row["platform"], game)
                       for game, row in navigation.games.items()
                       if not (row["platform"] == "ports" and row.get("format") == "native")}

    def snapshot(self):
        from gaming_session import token_for
        snapshot = self.owner.snapshot()
        rows = []
        for job in snapshot["jobs"]:
            row = self.navigation.games.get(job["game"], {}) if job["library"] == self.navigation.library else {}
            title = row.get("title", "")
            token = token_for(job["library"], row["platform"], job["game"]) if row.get("platform") else ""
            rows.append(dict(job, token=token, title=title[:160] if isinstance(title, str) else ""))
        origins = self.live_origins() if self.live_sources is not None else ()
        return dict(snapshot, jobs=tuple(rows), origins=origins)

    def live_origins(self):
        """Read-only proof of the affected completed job, on storage worker.

        The cache is presentation only. The dispatcher repeats the proof
        through the existing broker when the renderer has stopped.
        """
        from download_personal import token_for_key, prove
        from download_transfer import Transfer
        from download_host import Destination
        from library import Entry, file_under
        from live_origin import origin_row
        def admitted():
            return (not self.finished and not self.live_closed and self.renderer is not None
                    and self.pending is None and self.claim is None
                    and self.owner.admission.phase == "BROWSING")
        if not admitted():
            return ()
        available = {source.identity: source for source in self.live_sources()}
        jobs = tuple(reversed(self.owner.queue.snapshot()))
        if jobs:
            offset = self.live_cursor % len(jobs)
            jobs = jobs[offset:] + jobs[:offset]
            self.live_cursor += 1
        result = {}
        active = set()
        budget = 1
        deadline = time.monotonic() + 18
        def guard():
            if not admitted() or time.monotonic() >= deadline:
                raise TimeoutError("Live origin proof interrupted")
        def fingerprint(source, members):
            # Cache only hints, not authority. Changes to any dependency
            # invalidate the hint; no whole-library walk.
            root = source.volume
            stamps = []
            for path in members:
                guard()
                info = file_under(root, path).lstat()
                stamps.append((info.st_dev, info.st_ino, info.st_size,
                               info.st_mtime_ns, info.st_ctime_ns))
            return source, tuple(stamps)
        for job in jobs:
            row = self.navigation.games.get(job.game, {})
            system = row.get("platform")
            if (job.phase != "COMPLETE" or job.library != self.navigation.library
                    or row.get("resource_revision") != job.revision
                    or system is None or system == "ports"):
                continue
            remote = token_for_key(f"{job.library}:{system}:{job.game}")
            active.add(job.transfer_id)
            source = available.get("usb-" + job.usb_uuid)
            current = self.live_cache.get(job.transfer_id)
            if source is not None and not source.readonly:
                try:
                    if current is None or current[1] != fingerprint(source, current[0]):
                        self.live_cache.pop(job.transfer_id, None)
                        current = None
                        if budget:
                            budget -= 1
                            access = self.owner.adapter.store.wire_access(job)
                            transfer = Transfer(self.owner.adapter.client, job,
                                                lambda kind: access(kind),
                                                key_reader=self.owner.adapter.key_reader)
                            plan = transfer.manifest.plan
                            if plan.system != system:
                                raise ValueError("Live origin platform mismatch")
                            directory = source.system_directory(system) / plan.directory
                            path = directory / plan.entrypoint
                            members = tuple(directory / item.path for item in plan.files)
                            before = fingerprint(source, members)
                            entry = Entry(f"{source.identity}:{path.relative_to(source.roms).as_posix()}",
                                          system, "", source.identity, path, "LOCAL", True)
                            dest = Destination(self.observe, job.usb_uuid)
                            try:
                                proof = prove(transfer.manifest, entry, source, dest.fd,
                                              revalidate=dest.inspect, key_reader=self.owner.adapter.key_reader,
                                              checkpoint=guard)
                                if (token_for_key(proof.remote_key) != remote
                                        or before != fingerprint(source, members)):
                                    raise ValueError("Live origin changed")
                            finally:
                                dest.close()
                            current = members, before
                            self.live_cache[job.transfer_id] = current
                except (OSError, ValueError, RuntimeError, KeyError):
                    self.live_cache.pop(job.transfer_id, None)
                    current = None
            else:
                self.live_cache.pop(job.transfer_id, None)
                current = None
            if current is not None:
                result[remote] = origin_row(system, remote, "usb")
            else:
                result.setdefault(remote, origin_row(system, remote, "cloud"))
        self.live_cache = {key: value for key, value in self.live_cache.items() if key in active}
        return tuple(result.values()) if admitted() else ()

    def external_state_required(self, jobs):
        """A completed matching download has an external state owner.

        Do not silently fall back to a second internal Cloud save when its
        external owner is absent. This is a conservative restriction, not a
        USB content proof or a Cloud capability grant.
        """
        from gaming_session import token_for
        result = set()
        for job in jobs:
            row = self.navigation.games.get(job.game, {})
            if (job.phase == "COMPLETE" and job.library == self.navigation.library
                    and row.get("resource_revision") == job.revision
                    and row.get("platform") and row["platform"] != "ports"):
                result.add(token_for(job.library, row["platform"], job.game))
        return sorted(result)

    def tick(self):
        with self.lock:
            if self.finished:
                return
            phase = self.owner.admission.phase
            renderer = self.life.ready()
            if phase in {"NEW", "RECOVERING"} and renderer and self.life.game_exited():
                if self.owner.recover(CATALOG):
                    self.renderer = renderer
            elif (phase in {"GAME","PAUSING","READY","RETURNING"} and renderer
                  and renderer != self.renderer and self.life.game_exited()):
                if self.claim is not None and not self.owner.adapter.quiet():
                    return
                if self.owner.returned(CATALOG):
                    self.renderer, self.claim, self.pending, self.bridge_used = renderer, None, None, False
            elif phase == "BROWSING":
                # A non-game ES settings reload may replace the renderer.
                # Only a new accredited renderer with no claimed launch
                # and no game unit may reopen scheduling.
                if (renderer is not None and renderer != self.renderer
                        and self.pending is None and self.claim is None and self.life.game_exited()):
                    self.renderer = renderer
                self.owner.observe(CATALOG if renderer == self.renderer and renderer is not None else TRANSITION)
            elif phase in {"GAME","NEW"}:
                # Do not probe USB/reservations or run control RPCs during
                # a game or before the first renderer has been accredited.
                return
            self.owner.tick()

    def library_peer(self, pid, *, refresh):
        self.life.peer(pid, library=True)
        if self.finished or not self.life.game_exited():
            raise PermissionError("USB library lifecycle uncertain")
        if refresh and self.pending is not None:
            raise PermissionError("Launch still pending")

    def authorize(self, pid, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ValueError("Invalid launch token")
        with self.lock:
            stamp = self.life.peer(pid, launch=True)
            if self.finished:
                raise PermissionError("Download session closed")
            if self.claim is not None:
                if self.claim != (stamp, token):
                    raise PermissionError("Another launch owns the download barrier")
                return self.owner.admission.phase == "GAME"
            if self.renderer is None or not self.life.game_exited():
                raise PermissionError("Download launch lifecycle uncertain")
            if self.pending is not None and self.pending != (stamp, token):
                raise PermissionError("Another launch is draining downloads")
            self.pending = stamp, token
            if self.owner.pause_for_launch():
                self.claim = self.pending
                self.pending = None
                self.bridge_used = False
                return True
            return False

    def catalog_aliases(self, games, volumes, jobs):
        from download_personal import prove, token_for_key
        from download_transfer import Transfer
        from download_host import Destination
        result = []
        deadline = time.monotonic() + 18
        def checkpoint():
            if time.monotonic() >= deadline:
                raise TimeoutError("Catalog proof deadline")
        for job in reversed(jobs):
            if time.monotonic() >= deadline:
                break
            row = self.navigation.games.get(job.game, {})
            system = row.get("platform")
            identity = "usb-" + job.usb_uuid
            if (job.phase != "COMPLETE" or job.library != self.navigation.library
                    or row.get("resource_revision") != job.revision or identity not in volumes):
                continue
            source, _ = volumes[identity]
            try:
                transfer = Transfer(self.owner.adapter.client, job,
                                    self.owner.adapter.store.wire_access(job),
                                    key_reader=self.owner.adapter.key_reader)
                plan = transfer.manifest.plan
                if plan.system != system:
                    continue
                path = source.system_directory(system) / plan.directory / plan.entrypoint
                local = token_for_key(f"{identity}:{path.relative_to(source.roms).as_posix()}")
                remote = token_for_key(f"{job.library}:{system}:{job.game}")
                entry = games.get(local)
                if entry is None or any(pair[0] == remote for pair in result):
                    continue
                dest = Destination(self.observe, job.usb_uuid)
                try:
                    proof = prove(transfer.manifest, entry, source, dest.fd,
                                  revalidate=dest.inspect, key_reader=self.owner.adapter.key_reader,
                                  checkpoint=checkpoint)
                    if token_for_key(proof.remote_key) == remote and token_for_key(proof.local_key) == local:
                        result.append([remote, local])
                finally:
                    dest.close()
            except (OSError, ValueError, RuntimeError, KeyError):
                continue
        return result

    def confirm_route(self, pid, remote, local, games, volumes):
        """Re-prove just the selected redirect after the download drain."""
        if (not isinstance(remote, str) or not TOKEN.fullmatch(remote)
                or not isinstance(local, str) or not TOKEN.fullmatch(local)):
            raise ValueError("Invalid live route identity")
        with self.lock:
            if (self.finished or self.bridge_used or self.owner.admission.phase != "GAME"
                    or self.claim != (self.life.peer(pid, launch=True), local)
                    or not self.life.game_exited() or not self.owner.adapter.quiet()):
                raise PermissionError("Live route launch barrier missing")
            from gaming_session import token_for
            jobs = [job for job in self.owner.queue.snapshot()
                    if job.library == self.navigation.library and job.game in self.navigation.games
                    and token_for(job.library, self.navigation.games[job.game]["platform"], job.game) == remote]
            entry = games.get(local)
            if entry is None:
                return False
            return [remote, local] in self.catalog_aliases({local: entry}, volumes, jobs)

    def save_aliases(self, pid, token, games, volumes):
        from download_personal import verified_pairs
        with self.lock:
            if (self.finished or self.bridge_used or self.owner.admission.phase != "GAME"
                    or self.claim != (self.life.peer(pid, launch=True), token)
                    or not self.life.game_exited()):
                raise PermissionError("Save alias launch barrier missing")
            return verified_pairs(self.owner, self.navigation, self.life.platform.mixed_session,
                                  games, volumes, token)

    def bridge(self, pid, token):
        """Cloud/native bridge must match the one already-persisted claim."""
        with self.lock:
            if (self.finished or self.bridge_used or self.owner.admission.phase != "GAME"
                    or self.claim != (self.life.peer(pid, launch=True), token)):
                raise PermissionError("Download launch barrier missing")
            self.bridge_used = True

    def request(self, pid, request):
        operation = request["op"]
        if operation == "r29-launch" and set(request) == {"op","secret","token"}:
            return {"ready": self.authorize(pid,request["token"])}
        with self.lock:
            self.life.peer(pid)
            if self.finished or self.owner.admission.phase != "BROWSING" or self.renderer is None or self.life.ready() != self.renderer:
                raise PermissionError("Download browsing unavailable")
            if operation == "r29-enqueue" and set(request) == {"op","secret","token","uuid"}:
                system, game = self.tokens[request["token"]]
                uuid = request["uuid"]
                row = self.navigation.games[game]
                for job in self.owner.queue.snapshot():
                    if (job.library, job.game, job.revision, job.usb_uuid) != (
                            self.navigation.library, game, row.get("resource_revision"), uuid):
                        continue
                    if job.phase not in {"COMPLETE", "FAILED", "CANCELLED"}:
                        return {"id": job.transfer_id}
                return {"id": self.owner.enqueue_catalog(self.navigation,system,game,uuid)}
            if operation in {"r29-hold","r29-cancel"}:
                expected = {"op","secret","id"} | ({"held"} if operation == "r29-hold" else set())
                if set(request) != expected or not isinstance(request["id"],str) or not IDENTITY.fullmatch(request["id"]):
                    raise ValueError("Invalid download action")
                if operation == "r29-hold":
                    self.owner.hold(request["id"],request["held"])
                else:
                    self.owner.cancel(request["id"])
                return {"ok": True}
            raise ValueError("Unknown download action")

    def finish(self):
        self.live_closed = True
        with self.lock:
            if self.finished:
                return
            # Retain the fence and join every local writer before closing.
            if self.renderer is not None:
                deadline = time.monotonic() + 75
                while not self.owner.stop():
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Download exit pause not verified")
                    time.sleep(.1)
            self.finished = True


@contextmanager
def session(platform, journal, protection):
    """Called only after gaming/1 confirm and before frontend credentials."""
    from download_host import open_owner
    from download_protocol import Client
    private_parent()
    path = PROFILE_PARENT / "downloads"
    with TrustedTree(PROFILE_PARENT, ()).open():
        path.mkdir(mode=0o700, exist_ok=True)
    with TrustedTree(path, ()).open():
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        client = Client(platform.media_gateway, authorized_pilot=True)
        if not client.navigation_admission:
            raise PermissionError("Cloud FIX1 unavailable")
        settings = platform.source_preferences or {}
        selected = frozenset(settings.get("usb_uuids", []))
        observe = lambda: live_inventory(protection=protection)
        life = Lifecycle(platform,journal)
        with open_owner(fd,client,observe,boot=journal.boot_id,
                        session=journal.state["cloud_session"],frontend_ready=life.frontend_ready,
                        game_exited=life.game_exited,permitted_volume=lambda uuid:not selected or uuid in selected,
                        folder=settings.get("usb_rom_root","roms"),
                        common_layout=settings.get("common_layout",False)) as owner:
            pilot = Pilot(owner,life,platform.navigation_view,observe)
            from dispatcher import sources
            pilot.live_sources = lambda: sources(settings, "USB", protection=protection)
            try:
                yield pilot
            finally:
                pilot.finish()
    finally:
        os.close(fd)


def launch_gate(credential, token):
    """Dispatcher-side gate; never bypass a present pilot credential."""
    if credential is None or "download_pilot" not in credential:
        return
    if credential["download_pilot"] is not True:
        raise PermissionError("Invalid download pilot credential")
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(75)
            connection.connect(credential["socket"])
            with connection.makefile("rwb") as stream:
                frame(stream,{"op":"r29-launch","secret":credential["secret"],"token":token})
                reply = frame(stream)
        if reply == {"ready":True}:
            return
        if reply != {"ready":False}:
            raise PermissionError("Download launch pause rejected")
        time.sleep(.2)
    raise TimeoutError("Download launch pause timeout")

def library_capabilities(credential, *, refresh=False):
    """Update the session's stale USB capability snapshot at a renderer boundary."""
    if credential is None or credential.get("download_pilot") is not True:
        return credential
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(30)
        connection.connect(credential["socket"])
        with connection.makefile("rwb") as stream:
            frame(stream, {"op": "r29-library" if refresh else "r29-library-status",
                           "secret": credential["secret"]})
            reply = frame(stream, limit=32768)
    if (set(reply) != {"writable", "completion", "aliases", "external_state_required"} or not isinstance(reply["writable"], dict)
            or not isinstance(reply["completion"], str) or not TOKEN.fullmatch(reply["completion"])):
        raise PermissionError("USB library refresh rejected")
    aliases = reply["aliases"]
    if (not isinstance(aliases, list) or len(aliases) > 128
            or any(not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]
                   or not all(isinstance(value, str) and TOKEN.fullmatch(value) for value in pair)
                   for pair in aliases)):
        raise ValueError("Invalid catalog alias list")
    external = reply["external_state_required"]
    if (not isinstance(external, list) or len(external) > 128
            or not all(isinstance(value, str) and TOKEN.fullmatch(value) for value in external)
            or len(set(external)) != len(external)):
        raise ValueError("Invalid external state owner list")
    return dict(credential, writable=reply["writable"], completion=reply["completion"],
                aliases=aliases, external_state_required=external)


def confirm_route(credential, remote, local):
    """Dispatcher-side confirmation cannot change the fenced launch token."""
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(30)
        connection.connect(credential["socket"])
        with connection.makefile("rwb") as stream:
            frame(stream, {"op": "r29-route-confirm", "secret": credential["secret"],
                           "remote": remote, "local": local})
            reply = frame(stream)
    if reply != {"ok": True}:
        raise PermissionError("Verified USB game changed during launch")
