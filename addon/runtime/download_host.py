# SPDX-License-Identifier: GPL-2.0-or-later
"""Trusted single-owner R29 session driver.

No activation policy, renderer assertions or writable destination are taken
from frontend requests. The existing supervisor must own this context until
all local I/O has joined, and provide live lifecycle callbacks.
"""
from contextlib import contextmanager
import json
import os
from threading import RLock
import time

from download_admission import Admission, verify_transfer
from download_controller import Controller
from download_install import DIRECTORY
from download_journal import open_queue
from download_plan import relative_parts
from download_protocol import Client, Manifest, pinned_key
from download_queue import BUSY, TERMINAL
from download_reservations import Reservations
from download_task import Task
from download_transfer import Transfer
from path_trust import descriptor_mount

MARGIN = 16 * 1024**2
INTERNAL_MARGIN = 16 * 1024**2
PEAK_OVERHEAD = 1024**2


def _open_volume(root):
    if not root.is_absolute() or ".." in root.parts:
        raise PermissionError("Invalid USB root")
    fd = os.open("/", DIRECTORY)
    try:
        for part in root.parts[1:]:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _volume(observe, uuid):
    matches = [v for v in observe()["usb"] if v.uuid == uuid]
    if len(matches) != 1 or matches[0].readonly:
        raise PermissionError("USB destination unavailable")
    return matches[0]


class Destination:
    """A pinned descriptor and freshly checked physical mount admission."""
    def __init__(self, observe, uuid):
        self.observe = observe
        self.volume = _volume(observe, uuid)
        self.fd = _open_volume(self.volume.root)
        try:
            if not self.inspect():
                raise PermissionError("USB mount changed")
        except BaseException:
            self.close()
            raise

    def inspect(self):
        try:
            v = _volume(self.observe, self.volume.uuid)
            if (v.mount_id, v.root, v.filesystem) != (
                    self.volume.mount_id, self.volume.root, self.volume.filesystem):
                return False
            new = _open_volume(v.root)
            try:
                return (descriptor_mount(new) == v.mount_id == descriptor_mount(self.fd)
                        and os.path.samestat(os.fstat(new), os.fstat(self.fd)))
            finally:
                os.close(new)
        except (OSError, ValueError, RuntimeError):
            return False

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class Adapter:
    def __init__(self, client, store, observe, *, folder, common_layout,
                 permitted_volume, key_reader=pinned_key):
        if not isinstance(client, Client) or not client.navigation_admission:
            raise PermissionError("FIX1 not negotiated")
        relative_parts(folder)
        if type(common_layout) is not bool:
            raise ValueError("Invalid USB layout")
        self.client, self.store, self.observe = client, store, observe
        self.folder, self.common_layout = folder, common_layout
        self.permitted_volume, self.key_reader = permitted_volume, key_reader
        self.ledger = Reservations()
        self.tasks = {}
        self.records = {}
        self.destinations = {}
        self.manifest = None
        self.pending = None
        self.evidence = None

    def _layout(self, job):
        raw = json.dumps([self.folder,self.common_layout], separators=(",",":")).encode()
        # The layout is durable before dispatch; a changed preference must
        # never redirect an unfinished install to another tree.
        access = self.store.layout_access(job)
        saved = access()
        if saved is None:
            if job.epoch or job.done:
                raise PermissionError("Missing download layout binding")
            access(raw)
        elif saved != raw:
            raise PermissionError("Download layout preference changed")

    def _load(self, job, manifest=None):
        if job.transfer_id in self.tasks:
            task = self.tasks[job.transfer_id]
            # Never replace a descriptor under a live worker. After an
            # unplug, only reopen the same UUID with a fresh mount lease.
            if task.inspect() or not task.slot.available():
                return task
            self.abandon(job.transfer_id)
        if self.permitted_volume(job.usb_uuid) is not True:
            raise PermissionError("USB outside admitted library")
        self._layout(job)
        transfer = Transfer(self.client, job, self.store.wire_access(job),
                            manifest, key_reader=self.key_reader)
        record = self.records.get(job.transfer_id)
        if record is None:
            record = self.store.open(job, transfer.manifest.plan,
                                     peak_bytes=job.total+PEAK_OVERHEAD,
                                     reserve_bytes=MARGIN,
                                     internal_required_bytes=INTERNAL_MARGIN+len(transfer.manifest.raw))
            self.records[job.transfer_id] = record
        destination = Destination(self.observe, job.usb_uuid)
        try:
            def inspect():
                return self.permitted_volume(job.usb_uuid) is True and destination.inspect()
            # A committed rename/cancel after a lost response needs only
            # reconciliation, not reservation for a second installation.
            publication = None if record.cleanup_pending else record.reconcile_publication(
                destination.fd, destination.volume.mount_id, usb_uuid=job.usb_uuid,
                revalidate=inspect, folder=self.folder, common_layout=self.common_layout)
            if publication is None and not record.cleanup_pending:
                status = self.ledger.restore(
                    record, destination.fd, observe=self.observe, revalidate=inspect,
                    folder=self.folder, common_layout=self.common_layout)
                if status != "RESERVED":
                    raise PermissionError(status)
            def write():
                if not inspect():
                    return False
                # Cancellation may need to remove only owned staging after a
                # verified remote stop; no new content is written in this case.
                if record.cleanup_pending:
                    return True
                peak, margin, internal = record.reservation_intent
                return self.ledger.revalidate(job.transfer_id, observe=self.observe,
                    remaining_bytes=peak-record.done, internal_remaining_bytes=internal) == "RESERVED"
            task = Task(transfer, record, destination.fd, destination.volume.mount_id,
                        inspect=inspect, write=write, folder=self.folder, common_layout=self.common_layout)
            self.tasks[job.transfer_id], self.destinations[job.transfer_id] = task, destination
            return task
        except BaseException:
            self.ledger.release(job.transfer_id)
            destination.close()
            raise

    def verify_admission(self, plan, job):
        if not isinstance(self.manifest, Manifest) or self.manifest.plan != plan:
            return False
        self._load(job, self.manifest)
        return True

    def verify_recovery(self, jobs):
        for job in jobs:
            if job.phase not in TERMINAL:
                task = self._load(job)
                if not task.slot.available() or task.inspect() is not True:
                    return False
                if job.phase == "PAUSED":
                    state = task.transfer.control("status") if task.transfer.row["remote"] else None
                    if state is not None and not state.stopped:
                        return False
                elif job.phase == "QUEUED" and task.transfer.row["intent"]:
                    return False
        return True

    def submit(self, action):
        if self.pending is not None:
            return False
        self.pending = action
        return True

    def verify_ack(self, transfer_id, epoch, outcome, done):
        from download_task import Evidence
        return self.evidence == Evidence(transfer_id,epoch,outcome,done)

    def abandon(self, transfer_id):
        task = self.tasks.get(transfer_id)
        if task is not None and not task.slot.available():
            raise RuntimeError("Cannot release live writer")
        self.tasks.pop(transfer_id,None)
        destination = self.destinations.pop(transfer_id,None)
        if destination is not None:
            destination.close()
        self.ledger.release(transfer_id)

    def quiet(self):
        return self.pending is None and all(t.slot.available() for t in self.tasks.values())

    def fence(self):
        for task in self.tasks.values():
            task.fence_writer()


class Owner:
    """Single serialized host API. Network/data reads run in the Task worker."""
    def __init__(self, queue, adapter, *, boot, session, frontend_ready, game_exited):
        self.queue, self.adapter = queue, adapter
        self.controller = Controller(queue, adapter)
        self.lock = RLock()
        self.completed = []
        self.admission = Admission(adapter.client,self.controller,boot=boot,session=session,
            stop_writer=adapter.fence,writer_quiescent=adapter.quiet,
            frontend_ready=frontend_ready,game_exited=game_exited,
            verify_transfer=self._verify_transfer)

    def _verify_transfer(self, state):
        row = next((j for j in self.queue.snapshot() if j.phase not in TERMINAL and j.epoch), None)
        task = self.adapter.tasks.get(row.transfer_id) if row is not None else None
        if row is not None and task is None:
            return False
        return verify_transfer(state,task.transfer if task else None)

    def enqueue(self, manifest, uuid):
        with self.lock:
            if self.admission.phase != "BROWSING":
                raise PermissionError("Downloads not admitted")
            plan = manifest.plan
            existing = [j for j in self.queue.snapshot() if j.key ==
                        (plan.library, plan.game, plan.revision, uuid)]
            for job in reversed(existing):
                if job.phase not in TERMINAL:
                    return job.transfer_id
                if job.phase == "COMPLETE":
                    from download_install import verify_published
                    if not self.adapter.permitted_volume(uuid):
                        raise PermissionError("USB outside admitted library")
                    dest = Destination(self.adapter.observe, uuid)
                    try:
                        deadline = time.monotonic() + 2
                        def checkpoint():
                            if time.monotonic() >= deadline:
                                raise TimeoutError("Installed content verification still pending")
                        verify_published(dest.fd, dest.volume.mount_id, plan,
                                         revalidate=dest.inspect, folder=self.adapter.folder,
                                         common_layout=self.adapter.common_layout, checkpoint=checkpoint)
                        return job.transfer_id
                    except FileNotFoundError:
                        # The installed file/directory disappeared; normal
                        # installer guards still prevent overwriting a partial tree.
                        pass
                    finally:
                        dest.close()
            self.adapter.manifest = manifest
            try:
                return self.controller.enqueue_verified(manifest.plan,uuid)
            finally:
                self.adapter.manifest = None
                bound = {job.transfer_id for job in self.queue.snapshot()}
                for identity in tuple(self.adapter.tasks):
                    if identity not in bound:
                        self.adapter.abandon(identity)
                for identity in tuple(self.adapter.records):
                    if identity not in bound:
                        self.adapter.records.pop(identity, None)

    def enqueue_catalog(self, navigation, system, game, uuid):
        with self.lock:
            if self.admission.phase != "BROWSING":
                raise PermissionError("Downloads not admitted")
            manifest = self.adapter.client.catalog_manifest(navigation,system,game)
            return self.enqueue(manifest,uuid)

    def hold(self, transfer_id, held=True):
        with self.lock:
            self.controller.hold(transfer_id, held)

    def cancel(self, transfer_id):
        with self.lock:
            self.controller.cancel(transfer_id)

    def observe(self, context):
        with self.lock:
            self.controller.observe(context)

    def snapshot(self):
        with self.lock:
            return self.controller.snapshot()

    def _ready(self):
        ready = []
        for job in self.queue.snapshot():
            if job.phase in TERMINAL:
                continue
            task = self.adapter.tasks.get(job.transfer_id)
            if task is None or not task.inspect():
                # Do not recreate an active task outside reconciliation.
                if job.phase in BUSY:
                    continue
                try:
                    task = self.adapter._load(job)
                except (OSError, ValueError, RuntimeError):
                    continue
            if task.inspect():
                ready.append(job.transfer_id)
        return ready

    def _dispatch(self, action):
        job = next(j for j in self.queue.snapshot() if j.transfer_id == action.transfer_id)
        task = self.adapter.tasks.get(job.transfer_id)
        if task is None or action.operation in {"START", "RECONCILE"}:
            task = self.adapter._load(job)
        if action.operation == "START":
            if self.admission.phase != "BROWSING":
                raise PermissionError("Fenced download start")
            task.start(action.epoch)
        elif action.operation == "RECONCILE":
            # Never open another writer before the previous thread joins.
            if not task.slot.available():
                task.fence_writer()
                task.slot.collect()
                if not task.slot.available():
                    return
            task.reconcile(action.epoch,cancel=job.cancel)
        elif action.operation == "CANCEL" and task.epoch != action.epoch:
            task.reconcile(action.epoch,cancel=True)
        else:
            task.request_stop(cancel=action.operation == "CANCEL")

    def tick(self):
        with self.lock:
            # Load/reconcile a recovered busy row before confirming admission.
            action = self.controller.step(ready_ids=self._ready())
            if action is not None:
                pending, self.adapter.pending = self.adapter.pending, None
                if pending != action:
                    raise RuntimeError("Download dispatch mismatch")
                try:
                    self._dispatch(action)
                except (OSError, ValueError, RuntimeError):
                    if action.operation != "RECONCILE":
                        self.controller.uncertain(action.transfer_id,action.epoch)
                    self.adapter.fence()
                    raise
            for job in self.queue.snapshot():
                if job.phase not in BUSY:
                    continue
                task = self.adapter.tasks.get(job.transfer_id)
                if task is None or task.epoch != job.epoch:
                    continue
                try:
                    result = task.poll()
                except (OSError, ValueError, RuntimeError):
                    # An interrupted storage or control operation is not
                    # terminal evidence. A subsequent tick reconciles it.
                    if job.phase != "RECOVERING":
                        self.controller.uncertain(job.transfer_id,job.epoch)
                    task.fence_writer()
                    raise
                if result is None:
                    if job.phase == "RUNNING":
                        observed = task.progress()
                        if observed is not None and observed.done > job.done:
                            self.adapter.evidence = observed
                            try:
                                self.controller.acknowledge(observed.transfer_id,observed.epoch,
                                                            observed.outcome,done=observed.done)
                            finally:
                                self.adapter.evidence = None
                    continue
                self.adapter.evidence = result
                try:
                    self.controller.acknowledge(result.transfer_id,result.epoch,result.outcome,done=result.done)
                finally:
                    self.adapter.evidence = None
                if result.outcome in TERMINAL:
                    if result.outcome == "COMPLETE":
                        self.completed.append((job.transfer_id,task.transfer.manifest.plan))
                    self.adapter.abandon(job.transfer_id)
            if not self.controller.snapshot()["available"] and self.queue.handoff_ready():
                self.controller.confirm_recovery()

    def inspect_completed(self, transfer_id, source):
        """Revalidate a completed job for the existing ordinary USB library.

        Completion hints are not catalog authority, even after restart.
        Never republish or overwrite files here. A missing USB or changed
        tree leaves the catalog unchanged.
        """
        from download_catalog import inspect
        with self.lock:
            job = next((j for j in self.queue.snapshot() if j.transfer_id == transfer_id), None)
            if job is None or job.phase != "COMPLETE":
                raise PermissionError("Download has not completed")
            task = self.adapter._load(job)
            try:
                return inspect(task.recovery,source,task.volume_fd,
                    revalidate=task.inspect, folder=self.adapter.folder,
                    common_layout=self.adapter.common_layout)
            finally:
                self.adapter.abandon(transfer_id)

    def recover(self, context):
        with self.lock:
            self.tick()
            if not self.controller.confirm_recovery():
                return False
            return self.admission.recover(context) is not None

    def enter(self, context):
        with self.lock:
            if not self.controller.confirm_recovery():
                return False
            return self.admission.enter(context) is not None

    def pause_for_launch(self):
        with self.lock:
            # The first false attestation must precede any wait on the writer.
            if not self.admission.pause():
                self.tick()
                return False
            return self.admission.claim_launch()

    def returned(self, context):
        with self.lock:
            return self.admission.return_to_catalog(context) is not None

    def stop(self):
        """Fence on exit; no automatic return or resume. May be retried."""
        with self.lock:
            if self.admission.phase == "GAME":
                # Game claim already left both barriers closed.
                return self.adapter.quiet() and self.controller.snapshot()["handoff_pending"]
            if self.admission.phase in {"BROWSING","PAUSING","READY","LEFT"}:
                if not self.admission.leave():
                    self.tick()
                    return False
                return True
            return False

    def close(self):
        # If interrupted, leave a durable RECOVERING row and signal all
        # workers. The context must not release its journal under a live
        # writer: bounded transport timeout or kernel I/O must finish first.
        with self.lock:
            self.adapter.fence()
            # A submitted but not yet dispatched operation is already in
            # the durable queue; do not execute it during shutdown.
            self.adapter.pending = None
            while not self.adapter.quiet():
                for task in self.adapter.tasks.values():
                    task.slot.collect()
                time.sleep(.02)
            for identity, task in tuple(self.adapter.tasks.items()):
                # Best effort only: a lost response leaves the journal
                # unresolved. Never assert a PAUSED ACK on shutdown.
                try:
                    task.request_stop()
                except (OSError, ValueError, RuntimeError):
                    pass
                self.adapter.abandon(identity)
            self.controller.close()


@contextmanager
def open_owner(directory_fd, client, observe, *, boot, session, frontend_ready,
               game_exited, permitted_volume, folder, common_layout, key_reader=pinned_key):
    with open_queue(directory_fd,with_recovery=True) as (queue,store):
        adapter = Adapter(client,store,observe,folder=folder,common_layout=common_layout,
                          permitted_volume=permitted_volume,key_reader=key_reader)
        owner = Owner(queue,adapter,boot=boot,session=session,frontend_ready=frontend_ready,
                      game_exited=game_exited)
        try:
            yield owner
        finally:
            owner.close()
