# SPDX-License-Identifier: GPL-2.0-or-later
"""Single synchronous local installer worker, independent of the wire protocol.

The existing trusted owner supplies a bounded block reader, admitted USB
descriptor, reservation check and cooperative stop predicate. The caller runs
this outside the controller lock and waits for it to return before releasing
the worker slot. No Cloud pause, transport completion, or queue ACK is implied.
"""
from dataclasses import dataclass
from pathlib import PurePosixPath

from download_recovery import BLOCK, Recovery


class _Stopped(Exception):
    pass


@dataclass(frozen=True)
class LocalResult:
    outcome: str
    done: int
    entrypoint: PurePosixPath | None = None


def run(recovery, volume_fd, mount, *, usb_uuid, revalidate, read, stop,
        progress=lambda done: None, folder="roms", common_layout=True):
    """Read one bounded block at a time; publish only through the existing Stage.

    read(path, offset, length) must supply exactly the requested bytes from the
    authenticated resource, with a bounded deadline. It receives a resource
    identifier (the normalized plan path), not a host destination path.
    Stop after the in-flight call returns; discard a block if the stop was
    requested during its read. A successful return proves only local I/O
    quiescence. The adapter must independently obtain effective Cloud pause.
    On an error leave staging hidden and reconcile; never invent FAILED/CANCELLED.
    """
    if not isinstance(recovery, Recovery):
        raise ValueError("Expected private recovery handle")

    def checkpoint():
        if stop():
            raise _Stopped()
        if revalidate() is not True:
            raise PermissionError("Download write lease revoked")

    options = dict(usb_uuid=usb_uuid, revalidate=revalidate, folder=folder,
                   common_layout=common_layout)
    verified = 0
    try:
        checkpoint()
        published = recovery.reconcile_publication(volume_fd, mount, **options,
                                                    checkpoint=checkpoint, durable=True)
        if published is not None:
            return LocalResult("LOCAL_PUBLISHED", recovery.done, published)

        # Prove all existing progress before exposing it as resumable.
        verified = recovery.verify_progress(volume_fd, mount, **options,
                                            checkpoint=checkpoint)
        with recovery.open_stage(volume_fd, mount, **options) as stage:
            stage.prepare_directories(checkpoint=checkpoint)
            for resource in recovery.plan.files:
                checkpoint()
                with recovery.resource(stage, resource.path) as writer:
                    while writer.offset < resource.size:
                        checkpoint()
                        offset = writer.offset
                        length = min(BLOCK, resource.size - offset)
                        data = read(resource.path, offset, length)
                        checkpoint()
                        if not isinstance(data, bytes) or len(data) != length:
                            raise ValueError("Invalid download block length")
                        writer.append(offset, data)
                        verified = recovery.done
                        progress(verified)
                checkpoint()
            if verified != sum(f.size for f in recovery.plan.files):
                raise ValueError("Incomplete checkpoint closure")
            entry = stage.publish(checkpoint=checkpoint)
            # If stop races the final rename, the local result is published,
            # not paused; the owner still waits for Cloud quiescence.
        return LocalResult("LOCAL_PUBLISHED", verified, entry)
    except _Stopped:
        # A stop during prefix verification has not established the offset.
        # Do not publish speculative progress as a queue PAUSED acknowledgement.
        return LocalResult("LOCAL_STOPPED", verified)


@dataclass(frozen=True)
class LocalObservation:
    transfer_id: str
    epoch: int
    result: LocalResult | None
    error: str | None


class WorkerSlot:
    """One local worker, with nonblocking stop and a joined-result barrier.

    The trusted adapter owns this slot. A stop request only sets an event;
    a result becomes observable only after the actual thread has exited.
    Cloud quiescence and durable queue ACK remain separate obligations.
    """
    def __init__(self):
        from threading import Lock
        self._lock = Lock()
        self._thread = None
        self._identity = None
        self._stop = None
        self._observation = None

    def start(self, transfer_id, epoch, task):
        from threading import Event, Thread
        from download_queue import identity
        if not identity(transfer_id) or type(epoch) is not int or epoch <= 0 or not callable(task):
            raise ValueError("Invalid local worker identity")
        with self._lock:
            if self._thread is not None:
                return False
            self._identity = (transfer_id, epoch)
            self._stop = Event()
            self._observation = None
            event = self._stop

            def execute():
                try:
                    result = task(event.is_set)
                    if not isinstance(result, LocalResult):
                        raise ValueError("Invalid local worker result")
                    observation = LocalObservation(transfer_id, epoch, result, None)
                except BaseException as error:
                    # No path, exception details, or credentials in the event.
                    # An unexpected error never asserts cancellation/completion.
                    observation = LocalObservation(transfer_id, epoch, None, type(error).__name__)
                with self._lock:
                    self._observation = observation

            self._thread = Thread(target=execute, name="masqelec-download-local")
            try:
                self._thread.start()
            except BaseException:
                self._thread = self._identity = self._stop = None
                raise
            return True

    def request_stop(self, transfer_id, epoch):
        with self._lock:
            if self._identity != (transfer_id, epoch) or self._thread is None:
                return False
            self._stop.set()
            return True

    def available(self):
        with self._lock:
            return self._thread is None

    def collect(self):
        """Nonblocking: no local ACK while a read/write/thread is in flight."""
        with self._lock:
            if self._thread is None or self._thread.is_alive():
                return None
            self._thread.join()
            result = self._observation
            if result is None:
                result = LocalObservation(*self._identity, None, "UNKNOWN_WORKER_OUTCOME")
            self._thread = self._identity = self._stop = self._observation = None
            return result
