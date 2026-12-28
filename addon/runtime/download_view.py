# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only destination model for the R29 controller, not a write lease."""
from collections import Counter

from download_plan import Plan
from download_storage import destination_check


def destinations(snapshot, *, plan=None, transport_available=False,
                 peak_bytes=None, reserve_bytes=None, reserved_by_uuid=None,
                 internal_required_bytes=None, internal_reserved_bytes=None):
    """Project an admitted storage snapshot without exposing mount paths.

    Sizes and reservations must come from the trusted owner. A Plan is not
    proof of authentication by itself. A future controller must revalidate
    every selection and authenticate the manifest before acquiring a lease.
    """
    volumes = tuple(snapshot["usb"])
    internal = snapshot["internal"]
    identities = Counter(v.uuid for v in volumes)
    reservations_known = (isinstance(reserved_by_uuid, dict)
                          and type(internal_required_bytes) is int
                          and internal_required_bytes >= 0
                          and type(internal_reserved_bytes) is int
                          and internal_reserved_bytes >= 0)
    required = (internal_required_bytes + internal_reserved_bytes
                if reservations_known else None)
    sizes = tuple(f.size for f in plan.files) if isinstance(plan, Plan) else None

    def row(volume, status, reserved=None):
        return {
            "id": volume.uuid, "filesystem": volume.filesystem,
            "total_bytes": volume.total, "used_bytes": volume.used,
            "free_bytes": volume.free, "readonly": volume.readonly,
            "reserved_bytes": reserved, "status": status,
            "selectable": status == "PREFLIGHT_OK",
        }

    usb = []
    for volume in sorted(volumes, key=lambda v: v.uuid):
        if identities[volume.uuid] != 1 or volume.uuid == "internal":
            continue
        reserved = reserved_by_uuid.get(volume.uuid, 0) if reservations_known else None
        if volume.readonly:
            status = "READ_ONLY"
        elif not reservations_known:
            status = "UNKNOWN_SIZE"
        else:
            status = destination_check(
                volume, file_sizes=sizes, peak_bytes=peak_bytes,
                reserve_bytes=reserve_bytes, reserved_bytes=reserved,
                internal=internal, internal_required_bytes=required)
        if transport_available is not True and status in {"PREFLIGHT_OK", "UNKNOWN_SIZE"}:
            status = "CLOUD_TRANSFER_UNAVAILABLE"
        usb.append(row(volume, status, reserved))
    return {
        "internal": (row(internal, "INTERNAL_DISABLED", internal_reserved_bytes)
                     if internal is not None else None),
        "usb": usb,
        "empty_usb": not usb,
    }
