# SPDX-License-Identifier: GPL-2.0-or-later
"""R29 single-owner scheduling boundary. No production transport is provided.

Only the trusted host may call this interface. The adapter verifies admission,
startup reconciliation and worker observations; it must not be a frontend IPC
client. Submission must be bounded and nonblocking, with no callbacks into
this controller. Actual transfer I/O happens outside the scheduling lock.
"""
from contextlib import contextmanager
from threading import Lock
from uuid import uuid4

from download_journal import open_queue
from download_plan import Plan
from download_queue import IDLE_MODES, TERMINAL, Context, Job


class Controller:
    def __init__(self, queue, adapter=None):
        self._lock = Lock()
        self._queue = queue
        self._adapter = adapter
        self._context = Context("UNKNOWN", False, False)
        self._fence = None
        self._reconciled = False
        self._checking_recovery = False
        self._closed = False

    def _check(self):
        if self._closed:
            raise RuntimeError("Download controller is closed")

    def close(self):
        """Revoke this handle before releasing the journal owner lock.

        This does not imply worker shutdown. Busy journal rows must be
        reconciled by the next owner, including after normal owner exit.
        """
        with self._lock:
            self._closed = True

    def observe(self, context):
        if not isinstance(context, Context):
            raise ValueError("Invalid host observation")
        with self._lock:
            self._check()
            # Observations never lift a handoff fence.
            self._context = context

    def confirm_recovery(self):
        """Require verified absence of orphan workers and recovered leases.

        The trusted adapter must verify staging, reservations, and any
        earlier worker before returning literal True. A bare transport
        connection or empty journal is not sufficient.
        """
        with self._lock:
            self._check()
            if self._checking_recovery:
                return False
            self._reconciled = False
            if self._adapter is None or not self._queue.handoff_ready():
                return False
            jobs = self._queue.snapshot()
            self._checking_recovery = True
        # Prefix inspection can take seconds or minutes on an old USB.
        # The controller must remain responsive and fence dispatch while
        # the trusted adapter runs the inspection outside the control lock.
        try:
            verified = self._adapter.verify_recovery(jobs) is True
        except BaseException:
            with self._lock:
                self._checking_recovery = False
            raise
        with self._lock:
            self._checking_recovery = False
            self._check()
            self._reconciled = (verified and self._queue.handoff_ready()
                                and jobs == self._queue.snapshot())
            return self._reconciled

    def enqueue_verified(self, plan, usb_uuid):
        """Accept only plans authenticated and reserved by the trusted adapter.

        The adapter checks the exact plan, selection, destination identity,
        and associated reservation. Plan construction alone is not trust.
        No external action is dispatched until the journal records the job.
        """
        if not isinstance(plan, Plan):
            raise ValueError("Invalid offline plan")
        with self._lock:
            self._check()
            if (self._adapter is None or not self._reconciled
                    or self._fence is not None or self._context.reason()):
                raise RuntimeError("Offline admission unavailable")
            job = Job(uuid4().hex, plan.library, plan.game, plan.revision,
                      usb_uuid, sum(f.size for f in plan.files))
            if self._adapter.verify_admission(plan, job) is not True:
                raise PermissionError("Offline plan or reservation not verified")
            self._queue.enqueue(job)
            return job.transfer_id

    def hold(self, transfer_id, held=True):
        with self._lock:
            self._check()
            self._queue.hold(transfer_id, held)

    def cancel(self, transfer_id):
        with self._lock:
            self._check()
            self._queue.cancel(transfer_id)

    def begin_handoff(self):
        """Fence scheduling BEFORE requesting a worker pause."""
        with self._lock:
            self._check()
            if self._fence is not None:
                raise RuntimeError("Download handoff already pending")
            self._fence = uuid4().hex
            return self._fence

    def _ready(self, token):
        return (self._fence is not None and token == self._fence
                and self._reconciled and self._queue.handoff_ready())

    def handoff_ready(self, token):
        with self._lock:
            self._check()
            return self._ready(token)

    def finish_handoff(self, token, context):
        """Trusted host reports the actual game/transition lifecycle.

        Keep the token throughout gameplay. A failed or aborted transition
        may also finish, but only after verified worker quiescence. Never
        use this method just because a pause request was submitted.
        """
        if not isinstance(context, Context):
            raise ValueError("Invalid host observation")
        with self._lock:
            self._check()
            if not self._ready(token) or context.mode not in IDLE_MODES:
                raise RuntimeError("Download handoff not ready or host not idle")
            self._context = context
            self._fence = None

    def step(self, *, ready_ids=()):
        """Submit at most one action, serialized with the handoff fence.

        ready_ids are freshly checked by the trusted owner (including
        current USB identity, manifest, reservation, and mount state).
        A submission returning anything but True is ambiguous; freeze the
        job rather than retrying a mutation. RECONCILE is a read-only query.
        The owner must report ACK timeout/lost response via uncertain().
        """
        with self._lock:
            self._check()
            if self._adapter is None:
                return None
            context = self._context
            if self._fence is not None or not self._reconciled:
                context = Context("TRANSITION", context.online, False)
            action = self._queue.next_action(context, ready_ids=ready_ids)
            if action is None:
                return None
            try:
                accepted = self._adapter.submit(action)
                if accepted is True:
                    return action
            except Exception:
                pass
            self._reconciled = False
            # Repeated query failures must not replay a mutation or advance
            # the recovery epoch indefinitely.
            if action.operation != "RECONCILE":
                self._queue.uncertain(action.transfer_id, action.epoch)
            raise RuntimeError("Download submission outcome unknown")

    def acknowledge(self, transfer_id, epoch, outcome, *, done):
        """Only authenticated, independently verified worker evidence."""
        with self._lock:
            self._check()
            if (self._adapter is None or
                    self._adapter.verify_ack(transfer_id, epoch, outcome, done) is not True):
                raise PermissionError("Unverified download acknowledgement")
            self._queue.acknowledge(transfer_id, epoch, outcome, done=done)

    def uncertain(self, transfer_id, epoch):
        with self._lock:
            self._check()
            self._reconciled = False
            self._queue.uncertain(transfer_id, epoch)

    def snapshot(self):
        """Read-only UI projection: no paths, credentials, or write handles."""
        with self._lock:
            self._check()
            jobs = self._queue.snapshot()
            return {
                "available": self._adapter is not None and self._reconciled
                             and self._queue.healthy(),
                "mode": self._context.mode,
                "handoff_pending": self._fence is not None,
                "worker_busy": not self._queue.handoff_ready(),
                "jobs": tuple({
                    "id": j.transfer_id, "library": j.library, "game": j.game, "revision": j.revision,
                    "usb_uuid": j.usb_uuid, "phase": j.phase,
                    "total_bytes": j.total, "done_bytes": j.done,
                    "held": j.held, "cancel_requested": j.cancel,
                    "can_hold": j.phase not in TERMINAL and not j.cancel,
                    "can_cancel": j.phase not in TERMINAL and not j.cancel,
                } for j in jobs),
            }


@contextmanager
def open_controller(directory_fd, adapter=None, *, adapter_factory=None):
    """Own the private queue for the entire trusted controller lifetime.

    The integration adapter can be constructed from the same owner's recovery
    store; it must never acquire a second queue lock. The caller must stop/join
    its worker and inspections before leaving the owner context. No factory is
    installed by the production supervisor until the contract is negotiated.
    """
    if adapter is not None and adapter_factory is not None:
        raise ValueError("Choose one download adapter")
    with open_queue(directory_fd, with_recovery=adapter_factory is not None) as state:
        if adapter_factory is not None:
            queue, store = state
            adapter = adapter_factory(store)
        else:
            queue = state
        controller = Controller(queue, adapter)
        try:
            yield controller
        finally:
            controller.close()
