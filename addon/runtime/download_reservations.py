# SPDX-License-Identifier: GPL-2.0-or-later
"""Reservation ledger for a single future persistent installer owner.

Not a cross-process lock or durable recovery journal. The installer must
reconcile staging after restart before accepting new transfers.
"""
from threading import RLock

from download_storage import destination_check
from storage import IDENTITY


class Reservations:
    def __init__(self):
        self._lock = RLock()
        self._entries = {}

    def reserve(self, transfer_id, uuid, *, observe, file_sizes,
                peak_bytes, reserve_bytes, internal_required_bytes):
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
            reserved = sum(row[1] for row in self._entries.values()
                           if row[0] == uuid)
            internal_reserved = sum(row[2] for row in self._entries.values())
            status = destination_check(
                volume, file_sizes=file_sizes, peak_bytes=peak_bytes,
                reserve_bytes=reserve_bytes, reserved_bytes=reserved,
                internal=snapshot["internal"],
                internal_required_bytes=internal_required_bytes)
            if status != "PREFLIGHT_OK":
                return status
            if snapshot["internal"].free < internal_required_bytes + internal_reserved:
                return "INSUFFICIENT_INTERNAL_SPACE"
            self._entries[transfer_id] = (uuid, peak_bytes, internal_required_bytes,
                                          volume.mount_id, volume.root)
            return "RESERVED"

    def release(self, transfer_id):
        """Call only after completion or verified cleanup of staging."""
        with self._lock:
            return self._entries.pop(transfer_id, None) is not None
