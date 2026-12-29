# SPDX-License-Identifier: GPL-2.0-or-later
"""One admitted R29 job: wire identity, local writer and bilateral stop proof.

Methods are invoked by the trusted scheduling owner outside its control
lock; only the bounded read runs in the worker thread. The owner must retain
the journal and volume descriptor until the worker has been joined.
"""
from dataclasses import dataclass
from threading import Lock

from download_recovery import Recovery
from download_transfer import Transfer
from download_worker import WorkerSlot, run


@dataclass(frozen=True)
class Evidence:
    transfer_id: str
    epoch: int
    outcome: str
    done: int


class Task:
    def __init__(self, transfer, recovery, volume_fd, mount, *, inspect, write,
                 folder="roms", common_layout=True):
        if (not isinstance(transfer, Transfer) or not isinstance(recovery, Recovery)
                or recovery.plan != transfer.manifest.plan
                or recovery.transfer_id != transfer.job.transfer_id
                or recovery.usb_uuid != transfer.job.usb_uuid):
            raise ValueError("Download task binding mismatch")
        self.transfer, self.recovery = transfer, recovery
        self.volume_fd, self.mount = volume_fd, mount
        self.inspect, self.write = inspect, write
        self.options = dict(usb_uuid=recovery.usb_uuid, folder=folder, common_layout=common_layout)
        self.slot = WorkerSlot()
        self.epoch = None
        self.observed = None
        self.stop_requested = False
        self.cancel_requested = False
        self._progress_lock = Lock()
        self._progress = 0

    def _checkpoint_progress(self, done):
        # Called strictly after the resource checkpoint is fsynced.
        with self._progress_lock:
            self._progress = done

    def progress(self):
        with self._progress_lock:
            return None if self.epoch is None else self._evidence("PROGRESS",self._progress)

    def _publication(self):
        return self.recovery.reconcile_publication(self.volume_fd, self.mount, **self.options,
                                                  revalidate=self.inspect, durable=True)

    def start(self, epoch):
        if not self.slot.available() or type(epoch) is not int or epoch <= 0 or self.write() is not True:
            raise RuntimeError("Download task not ready")
        if self.epoch is not None and epoch <= self.epoch:
            raise ValueError("Stale local task epoch")
        self.epoch, self.observed = epoch, None
        self._checkpoint_progress(0)
        self.stop_requested = self.cancel_requested = False
        # The local queue has already recorded RUNNING before this call.
        # A recovered uncertain start must use reconcile(), not this method.
        state = self.transfer.start()
        if state.state == "PAUSED" and state.stopped:
            state = self.transfer.control("resume", epoch=state.epoch)
        if state.state != "RUNNING":
            raise RuntimeError("Cloud start needs reconciliation")
        read = self.transfer.reader(state)
        if not self.slot.start(self.recovery.transfer_id, epoch,
            lambda stop: run(self.recovery, self.volume_fd, self.mount,
                             **self.options, revalidate=self.write, read=read, stop=stop,
                             progress=self._checkpoint_progress)):
            raise RuntimeError("Local download worker occupied")

    def fence_writer(self, *, cancel=False):
        """Signal only local I/O; no wire mutation or claim of quiescence."""
        self.stop_requested = True
        self.cancel_requested = self.cancel_requested or cancel
        if self.epoch is not None:
            self.slot.request_stop(self.recovery.transfer_id, self.epoch)

    def request_stop(self, *, cancel=False):
        """Fence local writes first, then ask Cloud to stop its source."""
        self.fence_writer(cancel=cancel)
        if self.transfer.row["remote"] is not None:
            # Always pause first: cancellation must not race a committed rename.
            state = self.transfer.control("status")
            return state if state.stopped else self.transfer.control("pause")
        return None

    def reconcile(self, epoch, *, cancel=False):
        """Recover after a lost command or process restart; never auto-resume."""
        if type(epoch) is not int or epoch <= 0:
            raise ValueError("Invalid local reconciliation epoch")
        if not self.slot.available():
            raise RuntimeError("Live worker must settle before reconciliation")
        self.epoch = epoch
        self.stop_requested = True
        self.cancel_requested = cancel
        # A dispatched start can have lost its opaque ID; the durably bound
        # request_id is the only authorized replay. No new request is minted.
        if self.transfer.row["intent"] and self.transfer.row["remote"] is None:
            self.transfer.start()
        if self.transfer.row["remote"] is not None:
            state = self.transfer.control("reconcile")
            if not state.stopped:
                self.transfer.control("pause")

    def poll(self):
        """Return terminal/paused queue evidence only after independent proofs.

        No evidence while either side has I/O outstanding. A corrupt stage,
        missing USB or ambiguous remote response leaves recovery pending.
        """
        if self.epoch is None:
            return None
        result = self.slot.collect()
        if result is not None:
            self.observed = result
        if not self.slot.available():
            return None
        if self.observed is None and not self.stop_requested:
            return None
        if self.observed is not None and self.observed.error and not self.stop_requested:
            self.request_stop()
        remote = self.transfer.row["remote"]
        state = self.transfer.control("status") if remote is not None else None
        if self.stop_requested and state is not None and not state.stopped:
            # Retry a safe idempotent pause, not a read or a resume.
            self.transfer.control("pause")
            return None
        # A prior cancellation may already have removed staging. Its durable
        # cleanup intent cannot be inspected as a partial installation.
        if self.cancel_requested and ((state is not None and state.state == "CANCELLED" and state.stopped)
                                      or state is None and self.recovery.cleanup_pending):
            if self.recovery.cleanup(self.volume_fd,self.mount,**self.options,
                                     revalidate=self.write) != "LOCAL_CLEANED":
                return None
            return self._evidence("CANCELLED",0)
        publication = self._publication()
        if publication is not None:
            if state is None or state.state == "CANCELLED":
                raise RuntimeError("Published content has no matching Cloud completion")
            complete = self.transfer.complete(verify_publication=lambda: self._publication() is not None,
                                              worker_joined=True)
            if complete.state != "COMPLETED" or not complete.stopped:
                return None
            return self._evidence("COMPLETE", self.recovery.done)
        if not self.stop_requested:
            # A local worker success without an independent published tree is
            # never a completion. Fence Cloud before any recovery attempt.
            self.request_stop()
            return None
        if state is not None and not self.transfer.stopped(state,worker_joined=True):
            return None
        if self.cancel_requested:
            if remote is not None:
                if state.state == "COMPLETED":
                    raise RuntimeError("Cloud completed without local publication")
                state = self.transfer.control("cancel")
                if state.state != "CANCELLED" or not state.stopped:
                    return None
            if self.recovery.cleanup(self.volume_fd,self.mount,**self.options,
                                     revalidate=self.write) != "LOCAL_CLEANED":
                return None
            return self._evidence("CANCELLED",0)
        if state is not None and state.state != "PAUSED":
            raise RuntimeError("Cloud terminal state conflicts with unpublished content")
        done = self.recovery.verify_progress(self.volume_fd,self.mount,**self.options,
                                             revalidate=self.inspect)
        return self._evidence("PAUSED",done)

    def _evidence(self, outcome, done):
        return Evidence(self.recovery.transfer_id,self.epoch,outcome,done)
