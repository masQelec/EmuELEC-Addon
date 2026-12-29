# SPDX-License-Identifier: GPL-2.0-or-later
"""R29 offline-install scheduling model, independent of transport and UI.

One persistent owner is required. The injected save callback must durably
replace its private journal before any returned action is dispatched.
This module does not perform transfers, grant filesystem access or publish
installations. All acknowledgements come from the trusted installer.
"""
from dataclasses import asdict, dataclass, replace
import json
import re
from threading import RLock

from storage import IDENTITY

MAX_JOBS = 128
MAX_JOURNAL = 256 * 1024
MAX_BYTES = 2**63 - 1
TERMINAL = frozenset({"COMPLETE", "CANCELLED", "FAILED"})
BUSY = frozenset({"RUNNING", "PAUSING", "CANCELLING", "RECOVERING"})
PHASES = TERMINAL | BUSY | {"QUEUED", "PAUSED"}
IDLE_MODES = frozenset({"CATALOG", "KODI"})
MODES = IDLE_MODES | {"USB_GAME", "CLOUD_GAME", "NATIVE_GAME", "TRANSITION", "UNKNOWN"}


def identity(value):
    return isinstance(value, str) and IDENTITY.fullmatch(value) is not None


@dataclass(frozen=True)
class Context:
    mode: str
    online: bool
    resources_available: bool

    def __post_init__(self):
        if (not isinstance(self.mode, str) or self.mode not in MODES or type(self.online) is not bool
                or type(self.resources_available) is not bool):
            raise ValueError("Invalid download activity")

    def reason(self):
        if self.mode not in IDLE_MODES:
            return "GAME_OR_TRANSITION"
        if not self.online:
            return "NETWORK_UNAVAILABLE"
        if not self.resources_available:
            return "RESOURCE_PRIORITY"
        return None


@dataclass(frozen=True)
class Job:
    transfer_id: str
    library: str
    game: str
    revision: str
    usb_uuid: str
    total: int
    done: int = 0
    phase: str = "QUEUED"
    held: bool = False
    cancel: bool = False
    epoch: int = 0

    def __post_init__(self):
        if (not all(identity(value) for value in
                    (self.transfer_id, self.library, self.game, self.usb_uuid))
                or self.usb_uuid == "internal"
                or not isinstance(self.revision, str)
                or re.fullmatch(r"[a-f0-9]{64}", self.revision) is None
                or type(self.total) is not int or type(self.done) is not int
                or not 0 <= self.done <= self.total <= MAX_BYTES or self.total == 0
                or not isinstance(self.phase, str) or self.phase not in PHASES or type(self.held) is not bool
                or type(self.cancel) is not bool or type(self.epoch) is not int
                or not 0 <= self.epoch <= MAX_BYTES
                or self.phase == "COMPLETE" and self.done != self.total
                or self.phase in BUSY and self.epoch == 0
                or self.phase == "QUEUED" and (self.done != 0 or self.epoch != 0)
                or self.phase == "CANCELLING" and not self.cancel):
            raise ValueError("Invalid download job")

    @property
    def key(self):
        return self.library, self.game, self.revision, self.usb_uuid


@dataclass(frozen=True)
class Action:
    operation: str
    transfer_id: str
    epoch: int


def _validate(jobs):
    if (len(jobs) > MAX_JOBS or len({j.transfer_id for j in jobs}) != len(jobs)
            or sum(j.phase not in TERMINAL and j.epoch > 0 for j in jobs) > 1):
        raise ValueError("Invalid download queue")
    keys = [j.key for j in jobs if j.phase not in TERMINAL]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate pending installation")
    return tuple(jobs)


def encode(jobs):
    return json.dumps({"schema": 1, "jobs": [asdict(j) for j in _validate(jobs)]},
                      sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate journal field")
        result[key] = value
    return result


def decode(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_JOURNAL:
        raise ValueError("Invalid download journal size")
    value = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(value, dict) or set(value) != {"schema", "jobs"}
            or type(value["schema"]) is not int or value["schema"] != 1
            or not isinstance(value["jobs"], list) or len(value["jobs"]) > MAX_JOBS):
        raise ValueError("Invalid download journal")
    try:
        # Missing fields are invalid, not defaulted on recovery.
        if any(not isinstance(row, dict) or set(row) != set(Job.__dataclass_fields__)
               for row in value["jobs"]):
            raise ValueError("Invalid download journal row")
        return _validate(tuple(Job(**row) for row in value["jobs"]))
    except TypeError as error:
        raise ValueError("Invalid download journal row") from error


class Queue:
    def __init__(self, *, save, raw=None):
        self._lock = RLock()
        self._save = save
        self._poisoned = False
        self._jobs = () if raw is None else decode(raw)
        # A previous dispatch may have succeeded even if no ACK was recorded.
        # Do not retry it or release its slot until reconciliation is confirmed.
        recovered = tuple(replace(j, phase="RECOVERING", epoch=j.epoch + 1) if j.phase in BUSY else j
                          for j in self._jobs)
        if recovered != self._jobs:
            self._persist(recovered)

    def _persist(self, jobs):
        if self._poisoned:
            raise RuntimeError("Download journal requires reload and reconciliation")
        jobs = _validate(jobs)
        try:
            self._save(encode(jobs))
        except BaseException:
            # Even an fsync error may follow a successful rename.
            self._poisoned = True
            raise
        self._jobs = jobs

    def _replace(self, job):
        self._persist(tuple(job if row.transfer_id == job.transfer_id else row
                            for row in self._jobs))

    def _get(self, transfer_id):
        job = next((j for j in self._jobs if j.transfer_id == transfer_id), None)
        if job is None:
            raise KeyError(transfer_id)
        return job

    def snapshot(self):
        with self._lock:
            return self._jobs

    def enqueue(self, job):
        if not isinstance(job, Job) or job != replace(job, done=0, phase="QUEUED",
                                                       held=False, cancel=False, epoch=0):
            raise ValueError("Only a new download can be enqueued")
        with self._lock:
            self._persist((*self._jobs, job))

    def hold(self, transfer_id, held=True):
        if type(held) is not bool:
            raise ValueError("Invalid hold state")
        with self._lock:
            job = self._get(transfer_id)
            if job.phase in TERMINAL or job.cancel:
                raise ValueError("Download already terminal or cancelling")
            self._replace(replace(job, held=held))

    def cancel(self, transfer_id):
        with self._lock:
            job = self._get(transfer_id)
            if job.phase not in TERMINAL and not job.cancel:
                # A queued or stopped job also needs verified staging cleanup.
                self._replace(replace(job, cancel=True))

    def next_action(self, context, *, ready_ids):
        """Return at most one command. ready_ids are externally revalidated jobs.

        START/PAUSE/CANCEL must be dispatched by the sole owner. RECONCILE is
        a status query, not a replay of an uncertain mutation.
        No other job runs while a stop/cleanup/recovery acknowledgement is due.
        """
        ready = frozenset(ready_ids)
        with self._lock:
            if self._poisoned:
                raise RuntimeError("Download journal requires reload and reconciliation")
            active = next((j for j in self._jobs if j.phase in BUSY), None)
            if active is not None:
                if active.phase == "RECOVERING":
                    return Action("RECONCILE", active.transfer_id, active.epoch)
                if active.phase != "RUNNING":
                    return None
                if (active.cancel and context.mode in IDLE_MODES and context.resources_available
                        and active.transfer_id in ready):
                    self._replace(replace(active, phase="CANCELLING"))
                    return Action("CANCEL", active.transfer_id, active.epoch)
                if active.cancel or active.held or context.reason() or active.transfer_id not in ready:
                    self._replace(replace(active, phase="PAUSING"))
                    return Action("PAUSE", active.transfer_id, active.epoch)
                return None
            # Cleanup may write to USB, so do not start a new cleanup while
            # gaming, transitioning, or under resource pressure.
            if context.mode not in IDLE_MODES or not context.resources_available:
                return None
            # Cloud R30-C retains the single provider slot even while PAUSED.
            # Do not start a later job or dispatch a second cleanup while a
            # previously dispatched job still has a nonterminal identity.
            holder = next((j for j in self._jobs if j.phase not in TERMINAL and j.epoch > 0), None)
            candidates = (holder,) if holder is not None else self._jobs
            for job in candidates:
                if job.phase in TERMINAL or job.transfer_id not in ready:
                    continue
                if job.cancel:
                    self._replace(replace(job, phase="CANCELLING", epoch=job.epoch + 1))
                    return Action("CANCEL", job.transfer_id, job.epoch + 1)
            if context.reason():
                return None
            for job in candidates:
                if job.phase in {"QUEUED", "PAUSED"} and not job.held and job.transfer_id in ready:
                    self._replace(replace(job, phase="RUNNING", epoch=job.epoch + 1))
                    return Action("START", job.transfer_id, job.epoch + 1)
            return None

    def healthy(self):
        with self._lock:
            return not self._poisoned

    def handoff_ready(self):
        """A game must not assume a requested pause has already stopped I/O."""
        with self._lock:
            return not self._poisoned and not any(j.phase in BUSY for j in self._jobs)

    def acknowledge(self, transfer_id, epoch, outcome, *, done):
        """Accept only current-epoch, trusted durable installer observations.

        PAUSED: worker quiescent; done is verified resumable bytes.
        CANCELLED/FAILED: worker quiescent and owned staging reconciled.
        COMPLETE: installation, manifest and receipt independently verified.
        A lost or ambiguous response is NOT an acknowledgement.
        """
        allowed = {
            "RUNNING": {"PROGRESS", "PAUSED", "COMPLETE", "FAILED"},
            "PAUSING": {"PAUSED", "COMPLETE", "FAILED"},
            "CANCELLING": {"CANCELLED", "COMPLETE", "FAILED"},
            "RECOVERING": {"PAUSED", "CANCELLED", "COMPLETE", "FAILED"},
        }
        with self._lock:
            job = self._get(transfer_id)
            if (type(epoch) is not int or epoch != job.epoch
                    or outcome not in allowed.get(job.phase, ())
                    or type(done) is not int or not 0 <= done <= job.total
                    or outcome == "PROGRESS" and done < job.done
                    or outcome == "COMPLETE" and done != job.total
                    or outcome == "CANCELLED" and not job.cancel
                    or outcome in {"CANCELLED", "FAILED"} and done != 0):
                raise ValueError("Unexpected download acknowledgement")
            self._replace(replace(job, done=done,
                                  phase=job.phase if outcome == "PROGRESS" else outcome))

    def uncertain(self, transfer_id, epoch):
        """Freeze dispatch after a lost response rather than replaying it."""
        with self._lock:
            job = self._get(transfer_id)
            if type(epoch) is not int or job.epoch != epoch or job.phase not in BUSY:
                raise ValueError("Unexpected uncertain transfer")
            self._replace(replace(job, phase="RECOVERING", epoch=job.epoch + 1))

    def forget(self, transfer_id):
        """Remove only a terminal queue record, not content or save files."""
        with self._lock:
            job = self._get(transfer_id)
            if job.phase not in TERMINAL:
                raise ValueError("Download is not terminal")
            self._persist(tuple(row for row in self._jobs if row != job))
