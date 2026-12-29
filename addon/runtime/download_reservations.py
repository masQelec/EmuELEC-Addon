# SPDX-License-Identifier: GPL-2.0-or-later
"""Reservation ledger for a single future persistent installer owner.

Not a cross-process lock or durable recovery journal. The installer must
reconcile staging after restart before accepting new transfers.
"""
from threading import RLock

from download_storage import destination_check
from download_recovery import Recovery
from path_trust import descriptor_mount
from storage import IDENTITY


class Reservations:
    def __init__(self):
        self._lock = RLock()
        self._entries = {}

    def reserve(self, transfer_id, uuid, *, observe, file_sizes,
                peak_bytes, reserve_bytes, internal_required_bytes):
        return self._reserve(transfer_id, uuid, observe=observe, file_sizes=file_sizes,
                             peak_bytes=peak_bytes, reserve_bytes=reserve_bytes,
                             internal_required_bytes=internal_required_bytes)

    def restore(self, recovery, volume_fd, *, observe, revalidate,
                folder="roms", common_layout=True, checkpoint=lambda: None):
        """Rebuild from the private record and a fresh descriptor inspection.

        Hashing runs outside the ledger lock. Re-observe the same admitted mount
        before reserving; the owner also checks UUID/device generation and the
        exclusions in revalidate (without requiring a pre-existing reservation).
        No speculative progress or caller-provided byte credit is accepted.
        """
        if not isinstance(recovery, Recovery):
            raise ValueError("Expected private recovery handle")
        uuid = recovery.usb_uuid
        matches = [v for v in observe()["usb"] if v.uuid == uuid]
        if len(matches) != 1:
            return "VOLUME_UNAVAILABLE"
        volume = matches[0]
        if volume.readonly:
            return "READ_ONLY"
        if descriptor_mount(volume_fd) != volume.mount_id or revalidate() is not True:
            return "VOLUME_CHANGED"
        verified = recovery.verify_progress(
            volume_fd, volume.mount_id, usb_uuid=uuid, revalidate=revalidate,
            folder=folder, common_layout=common_layout, checkpoint=checkpoint)
        if revalidate() is not True:
            return "VOLUME_CHANGED"
        peak, margin, internal = recovery.reservation_intent
        return self._reserve(recovery.transfer_id, uuid, observe=observe,
                             file_sizes=[f.size for f in recovery.plan.files],
                             peak_bytes=peak, reserve_bytes=margin,
                             internal_required_bytes=internal, verified_bytes=verified,
                             expected=(volume.mount_id, volume.root, volume.filesystem))

    def _reserve(self, transfer_id, uuid, *, observe, file_sizes, peak_bytes,
                 reserve_bytes, internal_required_bytes, verified_bytes=0, expected=None):
        if not isinstance(transfer_id, str) or not IDENTITY.fullmatch(transfer_id):
            raise ValueError("Invalid transfer identity")
        if not isinstance(uuid, str) or not IDENTITY.fullmatch(uuid):
            raise ValueError("Invalid volume identity")
        with self._lock:
            if transfer_id in self._entries:
                return "TRANSFER_EXISTS"
            snapshot = observe()
            matches = [v for v in snapshot["usb"] if v.uuid == uuid]
            if len(matches) != 1:
                return "VOLUME_UNAVAILABLE"
            volume = matches[0]
            if expected is not None and (volume.mount_id, volume.root, volume.filesystem) != expected:
                return "VOLUME_CHANGED"
            reserved = sum(row[1] for row in self._entries.values()
                           if row[0] == uuid)
            internal_reserved = sum(row[2] for row in self._entries.values())
            status = destination_check(
                volume, file_sizes=file_sizes, peak_bytes=peak_bytes,
                reserve_bytes=reserve_bytes, reserved_bytes=reserved,
                internal=snapshot["internal"],
                internal_required_bytes=internal_required_bytes, verified_bytes=verified_bytes)
            if status != "PREFLIGHT_OK":
                return status
            if snapshot["internal"].free < internal_required_bytes + internal_reserved:
                return "INSUFFICIENT_INTERNAL_SPACE"
            self._entries[transfer_id] = (uuid, peak_bytes - verified_bytes, internal_required_bytes,
                                          volume.mount_id, volume.root, volume.filesystem, reserve_bytes)
            return "RESERVED"

    def revalidate(self, transfer_id, *, observe, remaining_bytes, internal_remaining_bytes):
        """Check remaining peak space, without counting already-staged bytes twice.

        A changed mount requires explicit recovery/re-reservation. This remains
        advisory; the trusted owner also verifies device generation, protected
        media exclusions and the descriptor-bound write lease.
        """
        if any(type(n) is not int or n < 0 for n in (remaining_bytes, internal_remaining_bytes)):
            return "UNKNOWN_SIZE"
        with self._lock:
            row = self._entries.get(transfer_id)
            if row is None:
                return "TRANSFER_UNAVAILABLE"
            uuid, peak, internal_peak, mount_id, root, filesystem, reserve = row
            if remaining_bytes > peak or internal_remaining_bytes > internal_peak:
                return "INVALID_PEAK_SIZE"
            snapshot = observe()
            matches = [v for v in snapshot["usb"] if v.uuid == uuid]
            if len(matches) != 1:
                return "VOLUME_UNAVAILABLE"
            volume = matches[0]
            if (volume.mount_id, volume.root, volume.filesystem) != (mount_id, root, filesystem):
                return "VOLUME_CHANGED"
            if volume.readonly:
                return "READ_ONLY"
            others = [entry for key, entry in self._entries.items() if key != transfer_id]
            reserved = sum(entry[1] for entry in others if entry[0] == uuid)
            internal_reserved = sum(entry[2] for entry in others)
            if remaining_bytes + reserve + reserved > volume.free:
                return "INSUFFICIENT_SPACE"
            internal = snapshot["internal"]
            if (internal is None or internal.readonly
                    or internal_remaining_bytes + internal_reserved > internal.free):
                return "INSUFFICIENT_INTERNAL_SPACE"
            return "RESERVED"

    def release(self, transfer_id):
        """Call only after completion or verified cleanup of staging."""
        with self._lock:
            return self._entries.pop(transfer_id, None) is not None
