#!/usr/bin/env python3
"""Independent supervisor. Tests use an injected platform and never call systemd."""
import argparse
import base64
import builtins
import contextlib
import fcntl
import json
import os
import pwd
import secrets
import stat
import tempfile
from pathlib import Path
import signal
from shlex import split
import subprocess
import sys
import time
from threading import local

from path_trust import TrustedTree
from profile_storage import PROFILE_DATA, CONTROL, control_lock
from launch_gate import LaunchCancelled, LaunchGate

ISOLATION = "masqelec-retro-isolation.service"
FRONTEND = "masqelec-retro-frontend.service"
SUPERVISOR = "masqelec-retro-supervisor.service"
RECOVERY = "masqelec-retro-recovery.service"
BOOT_TIMER = "masqelec-retro-boot-recovery.timer"
JOURNAL_PATH = "/storage/.config/masqelec-retro-prototype-supervisor"
LOCK_PATH = "/run/masqelec-retro-control"
DATA_PATH = "/var/lib/masqelec_retro"
PRIVATE_DATA = Path("/var/lib/private/masqelec_retro")
PERSISTENT_DATA = PROFILE_DATA
DATA_MOUNT = "var-lib-private-masqelec_retro.mount"
RUNTIME_USER = "masqelec-retro"
CGROUP_ROOTS = (Path("/sys/fs/cgroup"), Path("/sys/fs/cgroup/systemd"),
                Path("/sys/fs/cgroup/unified"))
SYSTEMD_RUN = "/usr/bin/systemd-run"
KODI = "kodi.service"
PVR_UNITS = ("service.tvheadend43.service", "service.tvheadend42.service")
CLOUD_ADDON = Path("/storage/.kodi/addons/service.cloud.masqelec")
MAX_RESTORE_ATTEMPTS = 3
HISTORICAL_RETRY_EXIT = 75


@contextlib.contextmanager
def perf_phase(name, *, cpu_clock=time.process_time):
    start, cpu = time.monotonic(), cpu_clock()
    try:
        yield
    finally:
        print(f"R32 PERF phase={name} elapsed_ms={(time.monotonic()-start)*1000:.1f} "
              f"cpu_ms={(cpu_clock()-cpu)*1000:.1f}", flush=True)


class Journal:
    def __init__(self, path, lock_path=None, boot_id=None):
        self.path = Path(path)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock_path = Path(lock_path) if lock_path else self.path
        self.lock_path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.boot_id = boot_id or Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        self.state = {"phase": "IDLE", "restore_pending": False, "attempts": 0}

    def write(self, phase, **changes):
        self.state.update(phase=phase, **changes)
        self.state["boot_id"] = self.boot_id
        record = {**self.state, "time": time.time()}
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path, prefix=".state-", delete=False) as stream:
            tmp = stream.name
            json.dump(record, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, self.path / "state.json")
        fd = os.open(self.path, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        with (self.path / "transitions.jsonl").open("a") as stream:
            stream.write(json.dumps(record) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    @contextlib.contextmanager
    def lock(self):
        with (self.lock_path / "session.lock").open("a") as lockfile:
            fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
            state_file = self.path / "state.json"
            if state_file.exists():
                self.state = json.loads(state_file.read_text())
                if (not isinstance(self.state, dict)
                        or type(self.state.get("restore_pending")) is not bool
                        or type(self.state.get("attempts")) is not int):
                    raise ValueError("Diario de recuperación inválido")
            for orphan in self.path.glob(".state-*"):
                orphan.unlink(missing_ok=True)
            yield


class Supervisor:
    def __init__(self, journal, platform, *, gaming=None, source="LOCAL", gate=None, mixed=None, navigation=None,
                 historical_mixed=None):
        self.journal = journal
        self.platform = platform
        self.gaming = gaming
        self.source = source
        self.gate = gate
        self.mixed = mixed
        self.historical_mixed = historical_mixed if historical_mixed is not None else mixed
        self.navigation = navigation
        self.navigation_view = None

    def media_gate(self):
        if self.gate is not None:
            self.platform.check_pvr()
            self.gate.await_media(bool(self.platform.pvr_pids))

    def admit(self, *, has_usb=True):
        if self.gaming is None:
            if self.gate is not None:
                self.media_gate()
                self.platform.admitted_source = "USB"
            return
        source = self.source
        if source not in {"LOCAL", "USB", "CLOUD"}:
            raise RuntimeError("Fuente no autorizada para Gaming v1")
        before = self.platform.kodi_invocation()
        client = self.gaming(self.journal.boot_id, None)
        mixed = None
        if (self.mixed is not None and source == "USB" and self.gate is not None
                and getattr(self.navigation_view, "offline_cache", False) is not True):
            from gaming_v1 import ProtocolError

            try:
                candidate = self.mixed(self.journal.boot_id, client.session)
                if candidate.enabled():
                    mixed = candidate
            except (OSError, ValueError, ProtocolError):
                print("EmuELEC: capability gaming-mixed no disponible", flush=True)
        if not has_usb and mixed is None and self.navigation_view is None:
            self.gate.publish("EMPTY_USB")
            raise LaunchCancelled("No se encontraron juegos USB")
        self.journal.write("CLOUD_PREPARE", cloud_session=client.session, cloud_source=source,
                           cloud_boot=self.journal.boot_id, kodi_before=before, cloud_phase="prepare", cloud_retirement=None)
        if source == "CLOUD":
            import cloud_pilot as pilot

            client.pilot_operation("prepare")
            client.prepare(source, resources=(pilot.RESOURCE,))
            self.platform.prepare_pilot_binding()
        else:
            client.prepare(source)
        self.media_gate()
        self.journal.write("CLOUD_CONFIRM", restore_pending=True, cloud_phase="confirm")
        client.confirm()
        self.journal.write("CLOUD_CONFIRMED", cloud_phase="confirmed")
        if source == "CLOUD":
            self.platform.confirm_pilot_binding(client)
        if mixed is not None:
            from gaming_session import Session

            try:
                self.platform.mixed_session = Session(mixed, mixed.open(), self.journal, navigation=self.navigation_view)
            except (ProtocolError, OSError, ValueError, subprocess.SubprocessError):
                print("EmuELEC: vista GamingCloud no disponible para esta sesión", flush=True)
        self.platform.check_pvr()
        if self.platform.kodi_invocation() != before:
            raise RuntimeError("La instancia Kodi cambió antes de STOP")
        self.platform.admitted_source = source
        if source == "USB" and isinstance(self.platform, Systemd):
            self.platform.download_journal = self.journal

    def historical_mixed_pending(self):
        state = self.journal.state
        return (state.get("mixed_reservation") is not None
                and state.get("cloud_boot") != self.journal.boot_id)

    def retire_historical_mixed(self):
        """Only reconcile a historical reservation; do not stop current processes."""
        from gaming_v1 import uuid_text
        from gaming_session import clear_handoff

        state = self.journal.state
        historical_boot = state.get("cloud_boot")
        session = state.get("cloud_session")
        reservation = state.get("mixed_reservation")
        if (not all(uuid_text(value) for value in (self.journal.boot_id, historical_boot,
                                                  session, reservation))
                or historical_boot == self.journal.boot_id
                or state.get("cloud_source") not in {"LOCAL", "USB"}
                or self.historical_mixed is None):
            raise RuntimeError("Gaming v1 necesita reconciliación externa de la sesión")
        # This is not the Kodi restart budget: record one attempt per invocation.
        attempts = state.get("historical_recovery_attempts", 0)
        if type(attempts) is not int or attempts < 0:
            raise ValueError("Contador de recuperación histórica inválido")
        self.journal.write("HISTORICAL_RECOVERY", historical_recovery_attempts=attempts + 1)
        try:
            kodi = self.platform.verify_boot_recovery(state.get("kodi_before"))
            if state.get("mixed_native") is not None:
                from native_mixed import validate_fields
                fields = validate_fields(state["mixed_native"])
                if fields["reservation"] != reservation:
                    raise RuntimeError("Native historical reservation mismatch")
            client = self.historical_mixed(self.journal.boot_id, session)
            client.reconcile_historical(historical_boot, reservation)
            if self.platform.verify_boot_recovery(state.get("kodi_before")) != kodi:
                raise RuntimeError("Kodi cambió durante la reconciliación histórica")
            # No intermediate journal write: keep both identifiers until local
            # cleanup and verification succeed, including after a lost response.
            if state.get("mixed_native") is not None:
                from native_mixed import absent, journal_transport
                absent(reservation, **({"transport": journal_transport(state)}
                                      if state.get("mixed_native_transport") else {}))
            clear_handoff(reservation, historical=True)
            if self.platform.verify_boot_recovery(state.get("kodi_before")) != kodi:
                raise RuntimeError("Kodi cambió durante la limpieza histórica")
        except Exception as error:
            self.journal.write("FAILED", error=str(error))
            raise
        self.journal.write("FAILED", cloud_session=None, mixed_reservation=None,
                           restore_pending=False, frontend_pending=False,
                           cloud_retirement="historical_recovered", cloud_exit_failed=True,
                           error="Previous boot interrupted Gaming",
                           **({"mixed_cache": False} if state.get("mixed_cache") is True else {}),
                           **({"mixed_native": None} if state.get("mixed_native") is not None else {}),
                           **({"mixed_native_transport": None} if state.get("mixed_native_transport") else {}))

    def retire_cloud(self):
        state = self.journal.state
        session = state.get("cloud_session")
        if self.historical_mixed_pending():
            return self.retire_historical_mixed()
        if session is None:
            return
        if self.gaming is None:
            raise RuntimeError("Gaming v1 necesita reconciliación externa de la sesión")
        if state.get("cloud_boot") != self.journal.boot_id:
            from gaming_v1 import uuid_text

            if (not uuid_text(state.get("cloud_boot")) or not uuid_text(session)
                    or state.get("cloud_source") not in {"LOCAL", "USB"}
                    or state.get("mixed_reservation")):
                raise RuntimeError("Gaming v1 necesita reconciliación externa de la sesión")
            recovered_kodi = self.platform.verify_boot_recovery(state.get("kodi_before"))
            client = self.gaming(self.journal.boot_id, session)
            client.historical_session_absent(state["cloud_source"])
            if self.platform.verify_boot_recovery(state.get("kodi_before")) != recovered_kodi:
                raise RuntimeError("Kodi cambió durante la reconciliación")
            self.journal.write("CLOUD_RETIRED", cloud_session=None, restore_pending=False,
                               frontend_pending=False, cloud_retirement="previous_boot_absent")
            return
        client = self.gaming(self.journal.boot_id, session)
        retirement = state.get("cloud_retirement")
        if retirement is None:
            status = client.call("status")
            if status["mode"] == "GAMING" and status["result"] == "CONFIRMED":
                retirement = "release" if state["cloud_phase"] == "confirmed" else "reconcile"
            elif status["mode"] == "DRAINING" and status["result"] in {"READY", "DRAINING", "BLOCKED"}:
                retirement = "cancel"
            elif (status["mode"] == "NORMAL" and status.get("reason") == "SESSION_UNKNOWN"
                  and state["cloud_phase"] == "prepare"):
                retirement = "discard" if state.get("cloud_source") == "CLOUD" else "none"
            else:
                raise RuntimeError("No se pudo reconciliar la sesión Gaming v1")
            self.journal.write("CLOUD_RETIRING", cloud_retirement=retirement)
        if retirement in {"release", "reconcile"}:
            if self.platform.kodi_invocation() == state["kodi_before"]:
                raise RuntimeError("Falta acreditar una instancia Kodi nueva")
            if state.get("mixed_reservation"):
                from gaming_session import recover

                if self.mixed is None:
                    raise RuntimeError("Falta el controlador de recuperación gaming-mixed")
                recover(self.mixed(self.journal.boot_id, session), self.journal, self.platform)
            client.release(reconciled=retirement == "reconcile")
        elif retirement == "cancel":
            client.cancel()
        elif retirement == "discard":
            client.pilot_operation("discard")
        elif retirement != "none":
            raise RuntimeError("Decisión de recuperación Gaming inválida")
        self.journal.write("CLOUD_RETIRED", cloud_session=None)


    def run(self, *, defer_release=False):
        with self.journal.lock():
            if (self.journal.state["restore_pending"] or self.journal.state.get("cloud_session")
                    or self.journal.state.get("mixed_reservation") is not None):
                raise RuntimeError("Una sesión previa requiere recuperación")
            failed = False
            try:
                self.journal.write("IDLE", attempts=0, historical_recovery_attempts=0,
                                   frontend_pending=False, error=None,
                                   cloud_exit_failed=None, kodi_handoff=False,
                                   launch_ui=self.gate.identity if self.gate else None)
                self.journal.write("PREFLIGHT")
                with perf_phase("preflight"):
                    self.platform.preflight()
                has_usb = True
                if self.gate is not None:
                    with perf_phase("usb_library"):
                        has_usb = self.platform.prepare_usb_library(self.gate)
                    if self.navigation is not None:
                        try:
                            with perf_phase("navigation"):
                                self.navigation_view = self.navigation()
                            self.platform.navigation_view = self.navigation_view
                        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError, TypeError):
                            print("EmuELEC: vista de navegación Cloud no disponible", flush=True)
                    if self.gaming is not None:
                        self.gate.publish("CLOUD_PREPARE")
                with perf_phase("admission"):
                    self.admit(has_usb=has_usb)
                if self.gate is not None:
                    self.gate.publish("STOPPING_KODI")
                    with perf_phase("handoff"):
                        self.gate.await_handoff()
                self.journal.write("STOPPING_KODI", restore_pending=True, kodi_handoff=True)
                with perf_phase("stop_kodi"):
                    self.platform.stop_kodi()
                self.journal.write("PREPARING")
                with perf_phase("prepare"):
                    self.platform.prepare()
                self.journal.write("STARTING_EMULATIONSTATION", frontend_pending=True)
                if self.gate is not None:
                    self.gate.publish("STARTING_EMULATIONSTATION")
                try:
                    with perf_phase("start_frontend"):
                        self.platform.start_frontend()
                except BaseException:
                    if isinstance(self.platform, Systemd):
                        self.platform.usb_service.close()
                    raise
                self.journal.write("RUNNING")
                self.platform.wait_frontend()
            except LaunchCancelled as error:
                failed = True
                self.journal.write("CANCELLED", error=str(error))
                if self.gate.stage().get("phase") not in {"BLOCKED", "EMPTY_USB"}:
                    self.gate.publish("CANCELLED")
            except Exception as error:
                failed = True
                self.journal.write("FAILED", error=str(error))
                print(f"EmuELEC: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
                if self.gate is not None:
                    from gaming_v1 import ProtocolError
                    if isinstance(error, ProtocolError) and error.code:
                        self.gate.publish("FAILED", cloud_reason=error.code)
                    else:
                        self.gate.publish("FAILED")
            # A startup pin can now be acquired before a frontend exists.
            # Never keep it on a failed handoff with no frontend to release it.
            if isinstance(self.platform, Systemd) and not self.journal.state["frontend_pending"]:
                self.platform.release_media()
            with perf_phase("restore"):
                return self.restore(failed, defer_release=defer_release)

    def reconcile_before_launch(self):
        """Retry an interrupted boot recovery while Kodi is still active."""
        with self.journal.lock():
            state = self.journal.state
            if self.historical_mixed_pending():
                self.retire_historical_mixed()
            elif (state.get("cloud_session") and state.get("cloud_boot") != self.journal.boot_id):
                # retire_cloud validates the source, absence and local quiescence.
                self.retire_cloud()
                self.journal.write("FAILED", restore_pending=False, frontend_pending=False,
                                   cloud_exit_failed=True, error="Previous boot interrupted Gaming")

    def recover(self, *, check_supervisor=False):
        with self.journal.lock():
            if self.historical_mixed_pending():
                try:
                    self.retire_historical_mixed()
                except Exception as error:
                    print(f"EmuELEC: recuperación histórica pendiente: {error}",
                          file=sys.stderr, flush=True)
                    return False
                return True
            if check_supervisor:
                self.platform.wait_state(SUPERVISOR, {"inactive", "failed"}, 8)
                self.platform.verify_empty_cgroup(f"/system.slice/{SUPERVISOR}")
            if not self.journal.state["restore_pending"]:
                if self.journal.state.get("cloud_session"):
                    return self.restore(self.journal.state.get("cloud_exit_failed", True) is not False)
                return self.journal.state["phase"] != "FAILED"
            previous_boot = self.journal.state.get("boot_id")
            if previous_boot != self.journal.boot_id:
                self.journal.write("RESTORING", previous_boot_id=previous_boot)
            for _ in range(MAX_RESTORE_ATTEMPTS):
                self.restore(self.journal.state.get("cloud_exit_failed", True) is not False)
                if not self.journal.state["restore_pending"]:
                    return True
            return False

    def restore(self, failed, *, defer_release=False):
        if defer_release and self.journal.state.get("cloud_session"):
            # Cloud requires the supervisor unit to be out of its cgroup.
            # ExecStopPost schedules the independent recovery after this exit.
            self.journal.write("CLOUD_FINALIZING", cloud_exit_failed=failed)
            return not failed
        if not self.journal.state["restore_pending"]:
            try:
                self.retire_cloud()
            except Exception as error:
                self.journal.write("FAILED", error=str(error))
                return False
            self.journal.write("FAILED" if failed else "COMPLETED")
            return not failed
        try:
            self.journal.write("STOPPING")
            if self.journal.state.get("mixed_reservation"):
                from gaming_session import stop_game

                stop_game(self.platform)
            if self.journal.state.get("frontend_pending"):
                self.platform.stop_frontend()
                self.journal.write("STOPPING", frontend_pending=False)
            self.journal.write("RESTORING")
            self.platform.cleanup()
            if not self.platform.kodi_active():
                attempts = self.journal.state["attempts"]
                if attempts >= MAX_RESTORE_ATTEMPTS:
                    raise RuntimeError("Presupuesto de arranque agotado")
                self.journal.write("STARTING_KODI", attempts=attempts + 1)
                if self.journal.state.get("launch_ui"):
                    self.platform.show_splash(returning=True)
                self.platform.start_kodi()
            if not self.platform.kodi_active():
                raise RuntimeError("Kodi no está activo tras la restauración")
            self.retire_cloud()
        except Exception as error:
            self.journal.write("FAILED", error=str(error))
            return False
        self.journal.write("FAILED" if failed else "COMPLETED", restore_pending=False)
        return not failed


class Systemd:
    def __init__(self, root, manual_clearance=False, proc=Path("/proc"), cgroups=CGROUP_ROOTS,
                 *, diagnostic=False, interactive=False, offline_usb=False):
        self.root = root
        self.manual_clearance = manual_clearance
        self.interactive = interactive
        self.offline_usb = offline_usb
        self.source_preferences = None
        self.pilot_credential = None
        self.pilot_bind = None
        self.usb_service = contextlib.ExitStack()
        self.mixed_session = None
        self.native_session = None
        self.native_runtime_snapshot = None
        self.navigation_view = None
        self.media_gateway = None
        self.download_pilot = None
        self.download_journal = None
        self.media_pin = None
        self.media_bind_option = None
        self.media_attempted = False
        self.local_native_attempted = False
        self.pvr_pids = {}
        self.admitted_source = None
        self.diagnostic = diagnostic
        self.proc = proc
        self.cgroups = cgroups
        self.kodi_group = "/system.slice/kodi.service"
        self._poll_local = local()

    @staticmethod
    def call(*args, timeout=30, check=True):
        return subprocess.run(args, timeout=timeout, check=check, text=True, capture_output=True)

    def property(self, unit, key):
        return self.call("systemctl", "show", "-p", key, "--value", unit).stdout.strip()

    @builtins.property
    def _poll_properties(self):
        return getattr(self._poll_local, "properties", None)

    @contextlib.contextmanager
    def session_poll(self, *, game=False):
        """One systemd query per observation; no reuse across commands or sleeps."""
        from cloud_game import UNIT
        units = [KODI, FRONTEND, *self.pvr_pids]
        if game:
            units.append(UNIT)
        if self._poll_properties is not None:
            raise RuntimeError("Nested systemd observation")
        records = None
        try:
            result = self.call("systemctl", "show", "--all", "-p", "Id", "-p", "LoadState",
                               "-p", "ActiveState", "-p", "SubState", "-p", "MainPID",
                               "-p", "ControlGroup", *units, check=False)
            parsed = {}
            for block in result.stdout.strip().split("\n\n"):
                props = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
                unit = props.get("Id")
                if (unit not in units or unit in parsed or
                        not all(key in props for key in ("LoadState", "ActiveState", "SubState",
                                                         "MainPID", "ControlGroup"))):
                    raise ValueError("Incomplete systemd observation")
                parsed[unit] = props
            if set(parsed) != set(units) or result.returncode:
                raise ValueError("Incomplete systemd observation")
            records = parsed
        except (OSError, ValueError, subprocess.SubprocessError):
            # Older systemd versions or unloaded transient units: use the
            # original individual queries rather than trusting partial output.
            pass
        self._poll_local.properties = records
        try:
            yield
        finally:
            self._poll_local.properties = None

    def unit_status(self, unit):
        if self._poll_properties is not None and unit in self._poll_properties:
            status = self._poll_properties[unit]
            returncode = 0
        else:
            result = self.call("systemctl", "show", "-p", "LoadState", "-p",
                               "ActiveState", "-p", "MainPID", unit, check=False)
            status = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
            returncode = result.returncode
        if status.get("LoadState") == "not-found":
            return "inactive", "0"
        if returncode or not status.get("ActiveState"):
            raise RuntimeError(f"No se pudo consultar {unit}")
        return status["ActiveState"], status.get("MainPID", "0")

    def cgroup_pids(self, group):
        parts = Path(group).parts
        if not group.startswith("/") or group == "/" or ".." in parts:
            raise ValueError("ControlGroup inesperado")
        pids = set()
        hierarchy = False
        for base in self.cgroups:
            if not (base / "cgroup.procs").is_file():
                continue
            hierarchy = True
            for entry in (base / group.lstrip("/")).rglob("cgroup.procs"):
                try:
                    pids.update(int(pid) for pid in entry.read_text().split())
                except FileNotFoundError:
                    continue
        if not hierarchy:
            raise RuntimeError("No se encontró una jerarquía cgroup legible")
        return pids

    def kodi_process(self, pid):
        process = self.proc / str(pid)
        try:
            if (process / "comm").read_text().strip() != "kodi.bin":
                return False
            executable = (process / "exe").readlink().name.removesuffix(" (deleted)")
            argv0 = (process / "cmdline").read_bytes().split(b"\0", 1)[0]
            return executable == "kodi.bin" and Path(os.fsdecode(argv0)).name == "kodi.bin"
        except FileNotFoundError:
            if not process.exists():
                return False
            # A comm match without corroboration is uncertain, not proof of exit.
            raise

    def kodi_state(self):
        try:
            if self._poll_properties is not None:
                props = self._poll_properties[KODI]
            else:
                result = self.call("systemctl", "show", "-p", "LoadState", "-p", "ActiveState",
                                   "-p", "SubState", "-p", "MainPID", "-p", "ControlGroup", KODI)
                props = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
            if props["LoadState"] != "loaded":
                return "unknown"
            state, substate, pid = props["ActiveState"], props["SubState"], int(props["MainPID"])
            group = props["ControlGroup"]
            if group:
                self.kodi_group = group
            if state == "activating":
                return "starting"
            if state == "deactivating":
                return "stopping"
            if state == "failed":
                return "failed"
            if state not in {"active", "inactive"}:
                return "unknown"
            members = self.cgroup_pids(self.kodi_group)
            if state == "active" and substate == "running" and pid in members:
                if any(self.kodi_process(member) for member in sorted(members)):
                    return "active"
                return "starting"
            if state == "inactive" and substate == "dead" and pid == 0 and not members:
                return "stopped"
        except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError):
            pass
        return "unknown"

    def kodi_active(self):
        return self.kodi_state() == "active"

    def kodi_invocation(self):
        value = self.property(KODI, "InvocationID")
        if (len(value) != 32 or any(ch not in "0123456789abcdef" for ch in value)
                or value == "0" * 32 or not self.kodi_active()):
            raise RuntimeError("Instancia Kodi sin verificar")
        return value

    def verify_boot_recovery(self, previous_kodi):
        invocation = self.kodi_invocation()
        if (not isinstance(previous_kodi, str) or len(previous_kodi) != 32
                or any(ch not in "0123456789abcdef" for ch in previous_kodi)
                or previous_kodi == "0" * 32 or invocation == previous_kodi):
            raise RuntimeError("Falta acreditar una instancia Kodi nueva tras reiniciar")
        for unit in (SUPERVISOR, FRONTEND, ISOLATION, "masqelec-retro-game.service"):
            reply = self.call("systemctl", "show", unit, "-p", "LoadState", "-p", "ActiveState",
                              "-p", "MainPID", "-p", "ControlPID", "-p", "Job", check=False)
            fields = dict(line.split("=", 1) for line in reply.stdout.splitlines() if "=" in line)
            if (fields.get("Job", "") not in {"", "0"} or
                    fields.get("LoadState") != "not-found" and (
                        reply.returncode or fields.get("ActiveState") not in {"inactive", "failed"}
                        or fields.get("MainPID") != "0" or fields.get("ControlPID") != "0")):
                raise RuntimeError(f"Unidad Gaming aún activa o no verificable: {unit}")
            self.verify_empty_cgroup("/system.slice/" + unit)
        if self.kodi_invocation() != invocation:
            raise RuntimeError("Kodi cambió durante la comprobación de recuperación")
        return invocation

    def verify_graphics_released(self):
        for process in self.proc.iterdir():
            if not process.name.isdecimal():
                continue
            if self.kodi_process(process.name):
                raise RuntimeError("Sigue vivo un proceso kodi.bin fuera del cgroup esperado")
            try:
                for descriptor in (process / "fd").iterdir():
                    try:
                        target = str(descriptor.readlink())
                    except FileNotFoundError:
                        continue
                    if target.startswith(("/dev/mali", "/dev/fb", "/dev/dri/")):
                        raise RuntimeError(f"El PID {process.name} conserva el recurso gráfico {target}")
            except (FileNotFoundError, ProcessLookupError):
                continue

    def check_isolation(self):
        try:
            pwd.getpwnam(RUNTIME_USER)
        except KeyError:
            pass
        else:
            raise RuntimeError("Una cuenta estática ocupa la identidad dinámica reservada")
        for path in (PERSISTENT_DATA.parent, PRIVATE_DATA.parent):
            parent = path.lstat()
            if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0
                    or stat.S_IMODE(parent.st_mode) != 0o700):
                raise RuntimeError("Almacenamiento de datos sin padre privado root")
        if (not stat.S_ISDIR(PERSISTENT_DATA.lstat().st_mode)
                or not stat.S_ISDIR(PRIVATE_DATA.lstat().st_mode)
                or not PRIVATE_DATA.is_mount()
                or not PRIVATE_DATA.samefile(PERSISTENT_DATA)):
            raise RuntimeError("Falta el montaje persistente privado del frontend")
        if Path("/proc/sys/fs/protected_hardlinks").read_text().strip() != "1":
            raise RuntimeError("El anfitrión no protege enlaces duros ajenos")

    def isolation_preflight(self):
        if any(self.unit_status(unit)[0] not in {"inactive", "failed"}
               for unit in (FRONTEND, SUPERVISOR)):
            raise RuntimeError("Hay una sesión activa o en transición")
        self.check_isolation()
        self.probe_isolation()

    def probe_isolation(self):
        verify_trusted_install(self.root)
        try:
            result = self.call(SYSTEMD_RUN, "--wait", "--pipe", "--collect", f"--unit={ISOLATION}",
                               *self.runtime_options(), "--property=TimeoutStartSec=15s",
                               "--property=RuntimeMaxSec=15s",
                               str(self.root / "runtime/seccomp-launch"), "--unit-probe", timeout=20)
        except subprocess.CalledProcessError as error:
            # systemd-run --pipe captures the canary's reason instead of sending
            # it to the journal. Keep the bounded diagnostic and fail closed.
            detail = (error.stderr or "").strip()[-2048:]
            if detail:
                print(f"EmuELEC: aislamiento rechazado ({error.returncode}): {detail}",
                      file=sys.stderr, flush=True)
            raise
        lines = result.stdout.splitlines()
        namespaces = next((line.split() for line in lines if line.startswith("mnt=")), [])
        if (len(namespaces) != 2 or not namespaces[1].startswith("net=")
                or namespaces[0].removeprefix("mnt=") == os.readlink("/proc/1/ns/mnt")
                or namespaces[1].removeprefix("net=") == os.readlink("/proc/1/ns/net")
                or not any(line.startswith("PASS herencia execve y fork:") for line in lines)):
            raise RuntimeError("La unidad canario no acreditó filtro y namespaces")
        if ((self.root / "vulkan-runtime/retroarch-vulkan").is_file()
                and (self.root / "platform.txt").read_text().strip() == "Amlogic-ng.arm"
                and "MASQELEC_NG_DUAL_ABI=PASS" not in lines):
            raise RuntimeError("El filtro heredado ARM64 no está acreditado")

    def check_pvr(self):
        for unit, pid in self.pvr_pids.items():
            if self.unit_status(unit) != ("active", pid):
                raise RuntimeError(f"Cambió el estado observado de {unit}")

    def preflight(self):
        if not self.manual_clearance and not self.interactive:
            raise RuntimeError("Falta autorización física y conformidad PVR/Cloud de esta sesión")
        if self.unit_status(BOOT_TIMER)[0] != "active" or self.call(
                "systemctl", "is-enabled", "--quiet", BOOT_TIMER, check=False).returncode:
            raise RuntimeError("El temporizador persistente de recuperación debe estar habilitado y activo")
        if not self.kodi_active():
            raise RuntimeError("Kodi debe estar activo y verificable al solicitar el ciclo completo")
        if self.unit_status(FRONTEND)[0] not in {"inactive", "failed"}:
            raise RuntimeError("El frontend ya está activo")
        # The supervisor already holds the session lock. Stop only our
        # editorial transport before any Kodi handoff.
        editorial_unit = "masqelec-retro-editorial-lookup.service"
        if self.unit_status(editorial_unit)[0] not in {"inactive", "failed"}:
            self.call("systemctl", "stop", editorial_unit)
        if self.unit_status(editorial_unit)[0] not in {"inactive", "failed"}:
            raise RuntimeError("Editorial transport did not stop")
        self.verify_empty_cgroup("/system.slice/" + editorial_unit)
        self.check_isolation()
        dependencies = set()
        for key in ("RequiredBy", "BoundBy", "ConsistsOf", "PropagatesStopTo"):
            dependencies.update(self.property(KODI, key).split())
        if dependencies.intersection(PVR_UNITS):
            raise RuntimeError("Una unidad PVR depende de la parada de Kodi")
        for unit in PVR_UNITS:
            state, pid = self.unit_status(unit)
            if state not in {"active", "inactive", "failed"}:
                raise RuntimeError(f"Unidad PVR en transición: {unit}")
            if state == "active":
                self.pvr_pids[unit] = pid
        expected = (self.root / "platform.txt").read_text().strip()
        current = {}
        for line in Path("/etc/os-release").read_text().splitlines():
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                if key == "COREELEC_ARCH":
                    current[key] = split(value)
        if current.get("COREELEC_ARCH") != [expected]:
            raise RuntimeError("ABI del paquete distinta al destino del firmware")
        if not (self.root / "bin/emulationstation").is_file():
            raise RuntimeError("Falta EmulationStation en el paquete")
        if expected == "Amlogic-ng.arm" and (self.root / "vulkan-runtime/retroarch-vulkan").is_file():
            # Kodi may strip the private loader's execute bit. Restore only
            # after authenticated R12 bundle verification, independently of
            # whether the user also owns native ports.
            verify_trusted_install(self.root)
            from native_runtime import bundle
            self.native_runtime_snapshot = bundle(self.root, restore_modes=True)
        self.probe_isolation()

    def prepare_usb_library(self, gate):
        from storage import observed_mounts, usb_protection_snapshot
        from dispatcher import catalog_entries, sources

        gate.check_cancelled()
        gate.publish("DISCOVERING_USB")
        if (self.root / "runtime/usb_persistence.py").is_file():
            from profiles import prepare_collection_mountpoints

            prepare_collection_mountpoints(PRIVATE_DATA)
        mounts = observed_mounts()
        if self.offline_usb and not cloud_absent(mounts):
            raise RuntimeError("GamingCloud apareció durante la preparación USB")
        available = sources(self.source_preferences, "USB", mounts=mounts,
                            protection=usb_protection_snapshot(mounts))
        gate.check_cancelled()
        gate.publish("CHECKING_LIBRARIES")
        has_usb = bool(catalog_entries(available, self.source_preferences))
        if (self.root / "native-runtime/receipt.json").is_file():
            from native_session import NativeSession

            runtime = self.native_runtime_snapshot
            options = {"verified_runtime": runtime} if runtime is not None else {}
            self.native_session = NativeSession.discover_usb(self.root, available, **options)
            has_usb = has_usb or self.native_session is not None
        if not has_usb and self.offline_usb:
            gate.publish("EMPTY_USB")
            raise LaunchCancelled("No se encontraron juegos USB")
        gate.check_cancelled()
        return has_usb

    def wait_state(self, unit, wanted, timeout):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            if self.unit_status(unit)[0] in wanted:
                return
            time.sleep(0.25)
        raise TimeoutError(f"{unit} no llegó a {wanted}")

    def verify_empty_cgroup(self, cgroup):
        if self.cgroup_pids(cgroup):
            raise RuntimeError(f"Persisten procesos en {cgroup}")

    def stop_kodi(self):
        if self.kodi_state() != "active":
            raise RuntimeError("Kodi cambió antes de la parada")
        print(f"R26 VISUAL KODI_STOP_BEGIN mono={time.monotonic():.3f}", flush=True)
        # Kodi's normal stop is mostly waiting. Prepare only CPU/IPC work
        # independent of its graphics devices, then join before checking Kodi.
        # No worker survives the transition or changes the game lifecycle.
        def stop():
            with perf_phase("kodi_stop_command", cpu_clock=time.thread_time):
                self.call("systemctl", "stop", KODI, timeout=40)

        if self.local_native_needed() or self.editorial_pin_needed():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=1, thread_name_prefix="kodi-stop") as worker:
                pending = worker.submit(stop)
                with perf_phase("startup_overlap", cpu_clock=time.thread_time):
                    self.prepare_local_native()
                    self.prepare_editorial_pin()
                pending.result()
        else:
            stop()
        deadline = time.monotonic() + 8
        while self.kodi_state() != "stopped":
            if time.monotonic() >= deadline:
                raise TimeoutError("Kodi no llegó a un estado detenido verificable")
            time.sleep(0.25)
        print(f"R26 VISUAL KODI_STOP_END mono={time.monotonic():.3f}", flush=True)

    def prepare(self):
        self.check_pvr()
        if self.kodi_state() != "stopped":
            raise RuntimeError("Kodi cambió de estado durante la transición")
        self.verify_graphics_released()
        if self.interactive and self.admitted_source == "USB":
            self.show_splash()

    def show_splash(self, *, returning=False):
        if not (self.root / "runtime/splash_handoff.py").is_file():
            return
        from splash_handoff import show

        try:
            if returning:
                self.verify_graphics_released()
            if show(self.root / "resources", returning=returning, language=None):
                print("EmuELEC: fondo de regreso a Kodi presentado" if returning else
                      "EmuELEC: fondo de transición presentado", flush=True)
        except (OSError, ValueError, RuntimeError) as error:
            print(f"EmuELEC: fondo de transición no disponible ({type(error).__name__})",
                  file=sys.stderr, flush=True)

    @staticmethod
    def runtime_options(*, cloud_pilot=False, mixed_game=False):
        # The canary and runtime share this security profile.
        inaccessible = ("-/flash -/storage/.update -/storage/.config -/storage/.kodi/userdata "
                        "-/storage/.cache -/storage/.mnt -/storage/.masqelec-retro -/emuelec "
                        "-/run/systemd/private -/run/dbus -/run/user")
        if cloud_pilot:
            inaccessible += " -/storage/emulators"
        # Do not let the game unit manage the live frontend directory.
        runtime = "masqelec-retro-game-runtime" if mixed_game else "masqelec-retro-runtime"
        settings = [
            "Type=exec", "KillMode=control-group", "SendSIGKILL=yes", "TimeoutStopSec=12s",
            "Restart=no", "DynamicUser=yes", f"User={RUNTIME_USER}", "SupplementaryGroups=audio video input",
            f"Requires={DATA_MOUNT}", f"After={DATA_MOUNT}",
            "StateDirectory=masqelec_retro", "StateDirectoryMode=0700",
            f"RuntimeDirectory={runtime}", "RuntimeDirectoryMode=0700",
            f"Environment=MASQELEC_DATA={DATA_PATH}", "UMask=0077", "NoNewPrivileges=yes",
            "CapabilityBoundingSet=", "ProtectSystem=strict", "ProtectHome=yes",
            "ProtectKernelTunables=yes", "ProtectControlGroups=yes", "PrivateTmp=yes",
            "ProtectKernelModules=yes", "PrivateNetwork=yes", "PrivateMounts=yes",
            "ReadOnlyPaths=/run", "ReadWritePaths=/run/masqelec-retro-runtime",
            "UnsetEnvironment=LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT GLIBC_TUNABLES",
            f"InaccessiblePaths={inaccessible}",
            "DevicePolicy=closed", "DeviceAllow=char-input r", "DeviceAllow=char-alsa rw",
            "DeviceAllow=/dev/fb0 rw", "DeviceAllow=/dev/mali0 rw", "DeviceAllow=/dev/dri/card0 rw",
        ]
        if mixed_game:
            # The pinned launcher expects this fixed logical path. Only inside the
            # game's mount namespace, overlay it with the game's own scratch area.
            settings.append("BindPaths=/run/masqelec-retro-game-runtime:/run/masqelec-retro-runtime:norbind")
        return [f"--property={item}" for item in settings]

    def retire_game_unit(self):
        from gaming_session import exited, UNIT
        from recovery_units import retire_transients

        exited(self)
        retire_transients(self.call, (UNIT,))

    def local_native_needed(self):
        return (not self.local_native_attempted and self.native_session is None
                and (self.admitted_source == "LOCAL"
                     or (self.admitted_source == "USB" and not self.offline_usb))
                and (self.root / "native-runtime/receipt.json").is_file())

    def prepare_local_native(self):
        if not self.local_native_needed():
            return
        from native_session import NativeSession

        self.local_native_attempted = True
        with perf_phase("native_discover", cpu_clock=time.thread_time):
            runtime = self.native_runtime_snapshot
            options = {"verified_runtime": runtime} if runtime is not None else {}
            self.native_session = NativeSession.discover(self.root, **options)

    def editorial_pin_needed(self):
        navigation = self.navigation_view
        return (not self.media_attempted and navigation is not None
                and getattr(navigation, "offline_cache", False) is not True
                and self.media_gateway is not None and self.media_gateway.supports_media_ro()
                and (self.mixed_session is None or self.mixed_session.navigation is navigation))

    def prepare_editorial_pin(self):
        if not self.editorial_pin_needed():
            return
        from media_ro import MediaPin

        self.media_attempted = True
        navigation = self.navigation_view
        pin = MediaPin(self.media_gateway, navigation.generation,
                       Path("/proc/sys/kernel/random/boot_id").read_text().strip())
        try:
            with perf_phase("editorial_pin", cpu_clock=time.thread_time):
                self.media_bind_option = pin.acquire()
        except (OSError, ValueError, RuntimeError) as error:
            # One optional attempt, never replay a mutation with uncertain outcome.
            code = getattr(error, "code", None) or type(error).__name__
            print("EmuELEC: editorial RO unavailable: " + code, flush=True)
        else:
            self.media_pin = pin
            navigation.media_ro = True
            print("EmuELEC: editorial media RO pinned", flush=True)

    def start_frontend(self):
        scope = []
        if self.admitted_source in {"LOCAL", "USB"}:
            source = self.admitted_source
            if not (self.root / "engines.json").is_file():
                raise RuntimeError("Falta el dispatcher de la fuente admitida")
            scope = [f"--setenv=MASQELEC_R15_SOURCE={source}"]
            frontend = ["--frontend", source]
        elif self.admitted_source == "CLOUD" and self.pilot_bind and self.pilot_credential:
            scope = [self.pilot_bind]
            # The existing ELF applies seccomp before the shell consumes the pilot credential.
            frontend = ["--frontend-diagnostic"]
        elif self.diagnostic and self.admitted_source is None:
            frontend = ["--frontend-diagnostic"]
        else:
            raise RuntimeError("Falta una fuente admitida para el frontend")
        profile_b = [f"--property=DeviceAllow=/dev/fb{index} rw" for index in (1, 2, 3)]
        command = [SYSTEMD_RUN, f"--unit={FRONTEND}",
                   *self.runtime_options(cloud_pilot=self.admitted_source == "CLOUD"), *profile_b, *scope,
                   "--property=StandardOutput=journal", "--property=StandardError=journal",
                   f"--property=BindsTo={SUPERVISOR}", f"--property=After={SUPERVISOR}"]
        launch = [str(self.root / "runtime/seccomp-launch"), *frontend]
        from storage import SOURCE_PREFERENCES, USB_PROTECTION, observed_mounts, usb_protection_snapshot

        credentials = {}
        available = ()
        if self.admitted_source == "CLOUD":
            credentials["r22-selection"] = self.pilot_credential
        if self.admitted_source == "USB":
            with perf_phase("usb_inventory"):
                mounts = observed_mounts()
            credentials[USB_PROTECTION.name] = usb_protection_snapshot(mounts)
            if (self.root / "runtime/usb_persistence.py").is_file():
                from dispatcher import catalog_entries, sources
                from usb_persistence import Broker, CREDENTIAL
                if not self.interactive:
                    from profiles import prepare_collection_mountpoints

                    prepare_collection_mountpoints(PRIVATE_DATA)
                available = sources(self.source_preferences or {}, "USB", mounts=mounts,
                                    protection=credentials[USB_PROTECTION.name])
                endpoint = Path("/run") / ("masqelec-retro-usb-" + secrets.token_hex(8))
                with perf_phase("usb_catalog"):
                    games = catalog_entries(available, self.source_preferences or {})
                from download_runtime import armed, session as download_session
                if armed():
                    # Explicit pilot is fail-closed; never silently launch without the barrier.
                    if (self.download_journal is None or self.media_gateway is None
                            or self.navigation_view is None):
                        raise PermissionError("MASTER download pilot requires Cloud FIX1 navigation")
                    self.download_pilot = self.usb_service.enter_context(download_session(
                        self,self.download_journal,credentials[USB_PROTECTION.name]))
                def refresh_library():
                    observed = sources(self.source_preferences or {}, "USB",
                                       protection=credentials[USB_PROTECTION.name])
                    return observed, catalog_entries(observed, self.source_preferences or {})
                credentials[CREDENTIAL] = self.usb_service.enter_context(Broker(
                    endpoint, available, games=games, download_pilot=self.download_pilot,
                    refresh_library=refresh_library if self.download_pilot is not None else None))
                if self.native_session is not None and self.native_session.usb_source is not None:
                    try:
                        self.native_session.attach_usb(available, credentials[CREDENTIAL])
                    except (OSError, ValueError, RuntimeError) as error:
                        print("EmuELEC: native USB omitted: " + str(error), flush=True)
                        self.native_session = None
                collections = PRIVATE_DATA / ".emulationstation/collections"
                command.append(f"--property=TemporaryFileSystem={collections}:size=4M,mode=1777,nosuid,nodev,noexec")
        if self.source_preferences is not None:
            credentials[SOURCE_PREFERENCES.name] = self.source_preferences
        if (self.native_session is not None and self.admitted_source == "USB"
                and self.native_session.usb_source is not None
                and self.native_session.usb_credential is None):
            self.native_session = None
        self.prepare_local_native()
        if self.mixed_session is not None and self.admitted_source == "USB":
            try:
                with perf_phase("native_admission"):
                    self.mixed_session.stage_native(self)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                from gaming_v1 import reason_code
                code = reason_code({"reason": getattr(error, "code", None)}, type(error).__name__)
                print("R26 NATIVE_ADMISSION=HOLD reason=" + code, flush=True)
        if self.mixed_session is not None:
            credentials["mixed-socket"] = self.usb_service.enter_context(self.mixed_session.socket())
        if self.native_session is not None and self.admitted_source in {"USB", "LOCAL"}:
            if self.mixed_session is not None:
                self.native_session.artwork_paused = self.mixed_session.artwork_paused
            credentials["native-selection"] = self.usb_service.enter_context(self.native_session.socket())
        try:
            with contextlib.ExitStack() as temporary:
                if self.admitted_source in {"USB", "LOCAL", "CLOUD"}:
                    from download_status import storage_status
                    try:
                        # Display only, even when the session cannot install to USB.
                        protection = credentials.get(USB_PROTECTION.name)
                        if protection is None:
                            protection = usb_protection_snapshot(observed_mounts())
                        storage_view = self.usb_service.enter_context(storage_status(
                            protection=protection,
                            paused=lambda: (any(session is not None and session.artwork_paused.is_set()
                                                for session in (self.mixed_session, self.native_session))
                                            or (self.download_pilot is not None
                                                and self.download_pilot.owner.admission.phase == "GAME")),
                            downloads=self.download_pilot.snapshot if self.download_pilot is not None else None,
                            origins=(lambda native=self.native_session: native.live_origin(self.navigation_view))
                                if self.native_session is not None else None,
                            unavailable="disabled" if self.admitted_source == "USB" else "usb-required",
                            permitted=lambda uuid: not (self.source_preferences or {}).get("usb_uuids")
                                or uuid in self.source_preferences["usb_uuids"]))
                    except (OSError, ValueError, RuntimeError):
                        print("R29 STORAGE_VIEW=UNAVAILABLE", flush=True)
                    else:
                        # seccomp-launch deliberately constructs a minimal environment.
                        # Pass the path via an immutable unit credential, not SetEnvironment
                        # (and not a credential containing the changing XML contents).
                        file = temporary.enter_context(tempfile.NamedTemporaryFile(mode="w", dir=LOCK_PATH))
                        file.write(str(storage_view) + "\n")
                        file.flush()
                        command.append(f"--property=LoadCredential=storage-view:{file.name}")
                provider = self.mixed_session if self.mixed_session is not None else self.navigation_view
                self.prepare_editorial_pin()
                if self.media_bind_option is not None:
                    command.append(self.media_bind_option)
                elif self.navigation_view is not None:
                    # Stable, bounded legacy artwork cache. Cloud's own RO
                    # editorial root is preferred whenever its pin succeeds.
                    cache = getattr(self.navigation_view, "persistent_cache", None)
                    if cache is not None:
                        try:
                            option = cache.bind_media()
                        except (OSError, ValueError):
                            pass
                        else:
                            self.navigation_view.image_cache = cache
                            command.append(option)
                if provider is not None:
                    with perf_phase("catalog_projection"):
                        catalog = self.usb_service.enter_context(provider.projection())
                    file = temporary.enter_context(tempfile.NamedTemporaryFile(mode="w", dir=LOCK_PATH))
                    file.write(catalog + "\n")
                    file.flush()
                    command.append(f"--property=LoadCredential=mixed-catalog:{file.name}")
                with perf_phase("scraper"):
                    token = self.start_scraper(available, temporary)
                if token:
                    file = temporary.enter_context(tempfile.NamedTemporaryFile(mode="w", dir=LOCK_PATH))
                    file.write(token + "\n")
                    file.flush()
                    command.append(f"--property=LoadCredential=scraper-token:{file.name}")
                for name, value in credentials.items():
                    file = temporary.enter_context(tempfile.NamedTemporaryFile(mode="w", dir=LOCK_PATH))
                    json.dump(value, file)
                    file.flush()
                    command.append(f"--property=LoadCredential={name}:{file.name}")
                with perf_phase("frontend_unit"):
                    self.call(*command, *launch)
        except BaseException:
            self.usb_service.close()
            raise

    def start_scraper(self, available, temporary):
        executable = self.root / "runtime/scraper_service.py"
        if not available or not executable.is_file():
            return None
        from scraper_service import MAX_CATALOG, SOCKET, UNIT, games_for
        from dispatcher import catalog_entries, key_for

        try:
            from scraper_credentials import load
            raw = load()
            games = games_for(catalog_entries(available, {}), key_for)
            if not games:
                return None
            token = secrets.token_hex(32)
            session = json.dumps({"secret": token, "games": games}).encode()
            if len(session) > MAX_CATALOG:
                raise ValueError("Scraper catalogue exceeds the session limit")
            credentials = []
            for name, content in (("catalog.json", session), ("provider.json", raw)):
                file = temporary.enter_context(tempfile.NamedTemporaryFile(dir=LOCK_PATH))
                file.write(content)
                file.flush()
                credentials.append(f"--property=LoadCredential={name}:{file.name}")
            self.call(
                SYSTEMD_RUN, "--collect", f"--unit={UNIT}", f"--property=BindsTo={SUPERVISOR}",
                f"--property=After={SUPERVISOR}", "--property=Type=exec",
                "--property=DynamicUser=yes", "--property=RuntimeDirectory=masqelec-retro-scraper",
                "--property=RuntimeDirectoryMode=0755", "--property=WorkingDirectory=/",
                "--property=ProtectSystem=strict", "--property=ProtectHome=yes",
                "--property=PrivateTmp=yes", "--property=PrivateDevices=yes",
                "--property=NoNewPrivileges=yes", "--property=CapabilityBoundingSet=",
                "--property=RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
                "--property=InaccessiblePaths=-/storage -/flash -/run/systemd/private -/run/dbus",
                f"--property=LoadCredential=scraper.py:{executable}", *credentials,
                "/usr/bin/python3", "-IB", f"/run/credentials/{UNIT}/scraper.py",
            )
            for _ in range(20):
                try:
                    if stat.S_ISSOCK(SOCKET.lstat().st_mode):
                        return token
                except FileNotFoundError:
                    pass
                time.sleep(0.1)
            raise RuntimeError("No se abrió el servicio de scraping")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            print("EmuELEC: proveedor de scraping USB no disponible", file=sys.stderr)
            return None

    def prepare_pilot_binding(self):
        import cloud_pilot as pilot

        pilot.engine_files(self.root)
        self.pilot_bind = pilot.bind_option(pilot.CACHE_OBJECT)
        pilot.prepare_target()

    def confirm_pilot_binding(self, client):
        import cloud_pilot as pilot

        receipt = pilot.cloud_handoff(client.pilot_operation("bind-source"), client.boot, client.session)
        if self.pilot_bind != pilot.bind_option(pilot.CACHE_OBJECT):
            raise PermissionError(pilot.BLOCKED)
        self.pilot_credential = receipt

    def wait_frontend(self):
        try:
            while True:
                with self.session_poll():
                    self.check_pvr()
                    frontend_active = self.unit_status(FRONTEND)[0] in {"activating", "active", "deactivating"}
                    if frontend_active and self.kodi_state() != "stopped":
                        raise RuntimeError("Kodi reapareció durante la emulación")
                if not frontend_active:
                    if self.property(FRONTEND, "Result") != "success":
                        raise RuntimeError("El frontend terminó con error")
                    self.stop_frontend()
                    return
                if self.download_pilot is not None:
                    self.download_pilot.tick()
                if self.mixed_session is not None:
                    self.mixed_session.poll(self)
                if self.native_session is not None:
                    self.native_session.poll(self)
                time.sleep(1)
        finally:
            self.usb_service.close()

    def stop_frontend(self):
        # The local native unit also BindsTo the frontend. On interrupted
        # recovery prove its cgroup empty before restoring Kodi.
        if (self.root / "native-runtime/receipt.json").is_file():
            from gaming_session import stop_game
            stop_game(self)
        if self.unit_status(FRONTEND)[0] not in {"inactive", "failed"}:
            self.call("systemctl", "stop", FRONTEND, timeout=20)
        self.wait_state(FRONTEND, {"inactive", "failed"}, 5)
        cgroup = self.call("systemctl", "show", "-p", "ControlGroup", "--value",
                           FRONTEND, check=False).stdout.strip()
        self.verify_empty_cgroup(cgroup or "/system.slice/" + FRONTEND)
        # Present the return background before potentially slow media release.
        # show_splash also verifies that no process owns the graphics devices.
        if self.interactive and self.kodi_state() == "stopped":
            self.show_splash(returning=True)
        self.release_media()

    def release_media(self):
        if self.media_pin is not None:
            try:
                self.media_pin.release()
            except (OSError, ValueError, RuntimeError) as error:
                print("EmuELEC: editorial pin retained for Cloud reconciliation: "
                      + type(error).__name__, flush=True)
            else:
                self.media_pin = None
                self.media_bind_option = None
                if self.navigation_view is not None:
                    self.navigation_view.media_ro = False

    def cleanup(self):
        # No firmware settings are altered. Process-local environment dies with the unit.
        pass

    def start_kodi(self):
        state = self.kodi_state()
        if state in {"unknown", "stopping"}:
            raise RuntimeError(f"Estado de Kodi no apto para recuperación: {state}")
        if state in {"stopped", "failed"}:
            self.call("systemctl", "start", KODI, timeout=45)
        until = time.monotonic() + 12
        while time.monotonic() < until:
            if self.kodi_active():
                time.sleep(2)
                if self.kodi_active():
                    return
            time.sleep(0.25)
        raise TimeoutError("Kodi no mantuvo su proceso multimedia activo")


def verify_trusted_install(root, *, pilot=False):
    paths = ["runtime/supervisor.py", "runtime/seccomp-launch", "runtime/frontend.sh",
             "runtime/retro-kodi-launch", "runtime/storage-setup.py", "runtime/profile_storage.py", "lib/libseccomp.so.2",
             "bin/emulationstation", "bin/retroarch", "runtime/path_trust.py"]
    if (root / "engines.json").exists() or (root / "engines.json").is_symlink():
        paths.extend(("engines.json", "runtime/dispatcher.py", "runtime/library.py",
                      "runtime/profiles.py", "runtime/editorial.py", "runtime/storage.py",
                      "runtime/gaming_v1.py", "runtime/native_registry.py", "runtime/native_library.py"))
        if (root / "runtime/launch_gate.py").is_file():
            paths.extend(("runtime/launch_gate.py", "runtime/recovery_units.py"))
        if (root / "runtime/splash_handoff.py").is_file():
            paths.extend(("runtime/splash_handoff.py", "resources/startup.png",
                          "resources/startup-1280x720.bgra", "resources/startup-1920x1080.bgra",
                          "resources/handoff-1280x720.bgra",
                          "resources/handoff-1920x1080.bgra", "resources/return-1280x720.bgra",
                          "resources/return-1920x1080.bgra", "resources/background-1280x720.bgra",
                          "resources/background-1920x1080.bgra"))
        if (root / "runtime/usb_persistence.py").is_file():
            paths.extend(("runtime/usb_persistence.py", "runtime/usb_gamelist.py",
                          "runtime/usb_collections.py",
                          "runtime/engines.py"))
        if (root / "runtime/scraper_service.py").is_file():
            paths.extend(("runtime/scraper_service.py", "runtime/scraper_credentials.py"))
        paths.extend(("runtime/theme_setup.py", "runtime/retro_preferences.py"))
        if (root / "runtime/arcade_progress.py").is_file() or (root / "runtime/gaming_session.py").is_file():
            paths.extend(("runtime/arcade_progress.py", "runtime/native_i18n.py",
                          "resources/locale/native.json"))
        if (root / "runtime/gaming_ipc.py").is_file():
            paths.append("runtime/gaming_ipc.py")
            if (root / "runtime/media_ro.py").is_file():
                paths.append("runtime/media_ro.py")
        if (root / "runtime/gaming_session.py").is_file():
            paths.extend(("runtime/gaming_mixed.py",
                          "runtime/gaming_catalog.py", "runtime/cloud_game.py", "runtime/gaming_session.py",
                          "runtime/cloud_pilot.py", "runtime/cloud_navigation.py", "runtime/remote_content.py",
                          "runtime/direct_content.py", "runtime/arcade_cache.py",
                          "runtime/native_mixed.py"))
    # The current storage snapshot imports part of this family already.
    # Require the full packaged set before a privileged import/activation.
    if os.path.lexists(root / "runtime/download_status.py"):
        paths.extend("runtime/" + name + ".py" for name in (
            "download_status", "download_view", "download_storage", "download_plan",
            "download_install", "download_queue", "download_journal", "download_reservations",
            "download_recovery", "download_controller", "download_worker", "download_catalog",
            "download_protocol", "download_transfer", "download_task", "download_personal", "download_admission",
            "download_host", "download_runtime", "live_origin", "cloud_signature", "native_cloud_catalog"))
    for name in ("runtime/play_history.py", "runtime/graphics_policy.py", "runtime/vulkan_runtime.py", "runtime/pause_theme.py"):
        if (root / name).exists() or (root / name).is_symlink():
            paths.append(name)
    if os.path.lexists(root / "vulkan-runtime"):
        paths.extend(("vulkan-runtime/receipt.json", "vulkan-runtime/icd.json",
                      "vulkan-runtime/lib/libvulkan.so.1", "vulkan-runtime/lib/libvulkan_panfrost.so"))
        if os.path.lexists(root / "vulkan-runtime/retroarch-vulkan"):
            paths.append("vulkan-runtime/retroarch-vulkan")
            if (root / "platform.txt").read_text().strip() == "Amlogic-ng.arm":
                from vulkan_runtime import NG_CORE, NG_SHARED, NG_EXTRA
                paths.extend(("runtime/seccomp-arm64-canary", NG_CORE, *NG_SHARED))
                extra = root / NG_EXTRA
                if extra.is_dir():
                    paths.extend(str(p.relative_to(root)) for p in sorted(extra.iterdir()))
    if (root / "native-runtime/receipt.json").is_file():
        paths.extend(("runtime/native_session.py", "runtime/native_runtime.py",
                      "native-runtime/receipt.json", "runtime/native-galaxy-launch"))
        from native_runtime import ENGINE
        if os.path.lexists(root / ENGINE):
            paths.append(ENGINE)
    if pilot:
        paths.extend(("runtime/cloud_pilot.py", "cores/mgba_libretro.so", "config/nes.cfg"))
    tree = TrustedTree(root, paths)
    tree.verify(tree.verify())


def interrupted(signum, _frame):
    raise InterruptedError(f"Señal {signum}")


def cloud_absent(mounts):
    cloud_root = Path("/storage/emulators")
    return (not os.path.lexists(CLOUD_ADDON) and
            not any(mount.root.is_relative_to(cloud_root) for mount in mounts))


def launch_command(python, script, gaming_options=(), *, interactive=False):
    script = str(script)
    allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/_.-"
    if any(c not in allowed for c in python + script + "".join(gaming_options)):
        raise ValueError("La ruta del paquete no es apta para ExecStopPost")
    recovery = [
        SYSTEMD_RUN, "--no-block", f"--unit={RECOVERY}", "--collect",
        "--property=Type=oneshot", "--property=TimeoutStartSec=480s",
        "--property=Restart=no", python, script, "recover", "--authorize-device", *gaming_options,
    ]
    return [
        SYSTEMD_RUN, f"--unit={SUPERVISOR}", "--collect", "--property=Type=exec",
        f"--property=Requires={DATA_MOUNT}", f"--property=After={DATA_MOUNT}",
        "--property=KillMode=control-group", "--property=TimeoutStopSec=180s",
        "--property=Restart=no", "--property=ExecStopPost=" + " ".join(recovery),
        python, script, "run", "--authorize-device",
        *(() if interactive else ("--confirm-pvr-cloud-idle",)), *gaming_options,
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("launch", "run", "recover", "inspect", "isolation-check"))
    parser.add_argument("--authorize-device", action="store_true")
    parser.add_argument("--confirm-pvr-cloud-idle", action="store_true")
    parser.add_argument("--gaming-cloud-addon", type=Path)
    parser.add_argument("--gaming-source", choices=("LOCAL", "USB", "CLOUD"), default="LOCAL")
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--source-preferences")
    parser.add_argument("--launch-ui")
    parser.add_argument("--offline-usb", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.action == "inspect":
        platform = Systemd(root)
        state = platform.kodi_state()
        print(json.dumps({"kodi": state, "cgroup": platform.kodi_group}, ensure_ascii=False))
        return 2 if state == "unknown" else 0
    if not args.authorize_device:
        parser.error("Las operaciones físicas requieren autorización explícita")
    gate = LaunchGate(args.launch_ui) if args.launch_ui else None
    if gate is not None:
        if (args.gaming_source != "USB" or args.source_preferences is None or args.diagnostic
                or args.action not in {"launch", "run"}):
            parser.error("Inicio interactivo USB inválido")
        if args.action == "launch":
            from storage import observed_mounts

            args.offline_usb = cloud_absent(observed_mounts())
            args.gaming_cloud_addon = None if args.offline_usb else CLOUD_ADDON
    if args.action in {"launch", "run"} and not args.confirm_pvr_cloud_idle and gate is None:
        parser.error("Se requiere conformidad explícita de Tvheadend y Cloud")
    if args.offline_usb and gate is None and args.action != "recover":
        parser.error("USB sin Cloud requiere inicio interactivo")
    if args.action in {"launch", "run"} and sum((bool(args.gaming_cloud_addon), args.diagnostic,
                                                  args.offline_usb)) != 1:
        parser.error("Selecciona admisión Gaming v1 o diagnóstico explícito")
    cloud_pilot = args.gaming_source == "CLOUD"
    if cloud_pilot and (not args.gaming_cloud_addon or args.source_preferences is not None):
        parser.error("El piloto GBA requiere el controlador Cloud y su selección fija")
    preferences = None
    if args.source_preferences is not None:
        from storage import validate_source_preferences

        if (args.action not in {"launch", "run"} or not (args.gaming_cloud_addon or args.offline_usb)
                or len(args.source_preferences.encode()) > 8192):
            parser.error("Las preferencias requieren una sesión Gaming v1 LOCAL/USB")
        try:
            preferences = validate_source_preferences(json.loads(
                base64.b64decode(args.source_preferences, altchars=b"-_", validate=True)))
        except (ValueError, RecursionError):
            parser.error("Preferencias de almacenamiento inválidas")
    if os.geteuid() != 0:
        parser.error("La activación del servicio requiere el gestor del sistema")
    verify_trusted_install(root, pilot=cloud_pilot)
    if args.action == "isolation-check":
        # Explicit canary operation. It never writes the session journal or controls Kodi.
        Path(LOCK_PATH).mkdir(mode=0o700, parents=True, exist_ok=True)
        with (Path(LOCK_PATH) / "session.lock").open("a") as lockfile:
            fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
            from recovery_units import restore_launch_modes
            restore_launch_modes(root)
            Systemd(root).isolation_preflight()
        print("PASS unidad canario de aislamiento")
        return 0
    gaming = None
    mixed = None
    historical_mixed = None
    navigation = None
    gaming_options = ()
    if args.gaming_cloud_addon:
        from gaming_v1 import Gaming, ProtocolError, installed_command
        from gaming_ipc import Gateway

        gateway = None
        try:
            gateway = Gateway()
        except (OSError, ValueError, ProtocolError) as error:
            if args.action in {"launch", "run"} and args.gaming_source in {"LOCAL", "USB"}:
                # Emergency admission only before a new LOCAL/USB session.
                # Never switch transport for an active or uncertain reservation.
                print(f"EmuELEC: IPC Cloud no disponible ({type(error).__name__}); "
                      "admisión LOCAL/USB de emergencia", flush=True)
            elif args.action != "recover":
                raise
        if gateway is not None:
            exchange = gateway.gaming
        elif args.action in {"launch", "run"} and args.gaming_source in {"LOCAL", "USB"}:
            exchange = installed_command(args.gaming_cloud_addon)
        else:
            exchange = None
        if exchange is not None:
            # The legacy diagnostic pilot is separate from the GamingCloud mixed hot path.
            pilot_command = installed_command(args.gaming_cloud_addon, pilot=True) if cloud_pilot else None
            gaming = lambda boot, session: Gaming(exchange, boot, session=session, pilot=pilot_command, ipc=gateway is not None)
        if gateway is not None and (root / "runtime/gaming_session.py").is_file():
            def historical_mixed(boot, session):
                from gaming_session import connection
                return connection(gateway, boot, session)

            if (root / "platform.txt").read_text().strip() == "Amlogic-ng.arm":
                mixed = historical_mixed
        gaming_options = ("--gaming-cloud-addon", str(args.gaming_cloud_addon), "--gaming-source", args.gaming_source)
    elif args.action == "recover" and not args.diagnostic and not args.offline_usb:
        # No IPC connection is needed when the boot journal has no Cloud session.
        # Recovery is socket-only: never switch transport for uncertain state.
        from gaming_v1 import Gaming
        from gaming_ipc import Gateway

        gateways = []
        def recovery_gateway():
            if not gateways:
                gateways.append(Gateway())
            return gateways[0]

        gaming = lambda boot, session: Gaming(recovery_gateway().gaming, boot, session=session, ipc=True)
        if (root / "runtime/gaming_session.py").is_file():
            def historical_mixed(boot, session):
                from gaming_session import connection
                return connection(recovery_gateway(), boot, session)

            if (root / "platform.txt").read_text().strip() == "Amlogic-ng.arm":
                mixed = historical_mixed
    elif args.diagnostic:
        gaming_options = ("--diagnostic",)
    elif args.offline_usb:
        gaming_options = ("--offline-usb", "--gaming-source", "USB")
    if gate is not None and args.action == "run" and (root / "runtime/cloud_navigation.py").is_file():
        from cloud_navigation import Navigation
        from navigation_cache import Cache

        def navigation():
            cache = None
            try:
                cache = Cache()
            except (OSError, ValueError, RuntimeError):
                print("R32 NAVIGATION_CACHE=UNAVAILABLE", flush=True)
            live = gateway if args.gaming_cloud_addon else None
            try:
                if live is None:
                    raise OSError("Cloud IPC offline")
                with perf_phase("navigation_index"):
                    if cache is not None:
                        view = cache.sync(live)
                    else:
                        view = Navigation(live.navigation, live.navigation_view())
            except (OSError, ValueError, RuntimeError, TypeError, KeyError):
                if cache is None:
                    raise
                view = cache.offline()
                view.persistent_cache = cache
                print("R32 NAVIGATION_CACHE=OFFLINE", flush=True)
                return view
            try:
                with perf_phase("navigation_sidecar"):
                    view.bind_native(live, cache=cache)
            except (OSError, ValueError, RuntimeError, TypeError, KeyError) as error:
                print("EmuELEC: native catalog HOLD: " + type(error).__name__, flush=True)
            view.persistent_cache = cache
            return view
    if args.action == "launch":
        CONTROL.mkdir(mode=0o700, exist_ok=True)
        with control_lock(CONTROL, "launch.lock", wait=15):
            if gate is not None:
                from recovery_units import provision, restore_launch_modes, retire_previous_session

                if root != Path("/storage/.kodi/addons/script.emuelec.masqelec"):
                    parser.error("El inicio desde Kodi requiere el addon instalado")
                try:
                    gate.check_cancelled()
                    restore_launch_modes(root)
                    launch_platform = Systemd(root)
                    # Reconcile a historical USB/LOCAL journal before checking idle units.
                    Supervisor(Journal(JOURNAL_PATH, LOCK_PATH), launch_platform,
                               gaming=gaming, mixed=mixed,
                               historical_mixed=historical_mixed).reconcile_before_launch()
                    verify_empty = launch_platform.verify_empty_cgroup
                    retire_previous_session(Systemd.call, verify_empty=verify_empty)
                    provision(root, Systemd.call, verify_empty=verify_empty)
                    from launch_gate import prune_failed_setup
                    try:
                        prune_failed_setup(CONTROL, gate.identity)
                    except (OSError, ValueError, RuntimeError) as error:
                        print("EmuELEC: limpieza UI diferida: " + type(error).__name__, flush=True)
                except LaunchCancelled:
                    gate.publish("CANCELLED")
                    return 0
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    print(f"EmuELEC: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
                    gate.publish("RECOVERY_SETUP_FAILED")
                    return 2
            command = launch_command(sys.executable, Path(__file__).resolve(), gaming_options,
                                     interactive=gate is not None)
            if gate is not None:
                command.extend(("--launch-ui", gate.identity))
            if preferences is not None:
                command.extend(("--source-preferences", args.source_preferences))
            # The child owns the session IPC lanes. Release the launcher's
            # connections before starting it, leaving capacity for editorial work.
            if args.gaming_cloud_addon and gateway is not None:
                gateway.close()
            subprocess.run(command, check=True, timeout=12)
            return 0
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    platform = Systemd(root, manual_clearance=args.confirm_pvr_cloud_idle, diagnostic=args.diagnostic,
                       interactive=gate is not None, offline_usb=args.offline_usb)
    platform.source_preferences = preferences
    if args.gaming_cloud_addon and args.action == "run":
        platform.media_gateway = gateway
    journal = Journal(JOURNAL_PATH, LOCK_PATH)
    supervisor = Supervisor(journal, platform, gaming=gaming, source=args.gaming_source, gate=gate,
                            mixed=mixed, navigation=navigation, historical_mixed=historical_mixed)
    if args.action == "run":
        group = f"/system.slice/{SUPERVISOR}"
        in_supervisor = any(line.rsplit(":", 1)[-1] == group
                            for line in Path("/proc/self/cgroup").read_text().splitlines())
        result = supervisor.run(defer_release=in_supervisor)
    else:
        try:
            result = supervisor.recover(check_supervisor=True)
        except BlockingIOError:
            # Another launch/recovery owns the journal; no mutation occurred.
            # Let the boot service retry later, never clear someone else's state.
            return HISTORICAL_RETRY_EXIT
    if args.action == "recover":
        if (supervisor.historical_mixed_pending() or
                (journal.state.get("mixed_cache") is True or journal.state.get("mixed_native") is not None)
                and journal.state.get("mixed_reservation")):
            return HISTORICAL_RETRY_EXIT
        if not (journal.state["restore_pending"] or journal.state.get("cloud_session")
                or journal.state.get("mixed_reservation")):
            return 0
        return 1
    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main())
