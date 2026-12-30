"""Session-scoped presentation hints. Never authorize a game or mutate USB."""
from dataclasses import replace
import hashlib
import re

TOKEN = re.compile(r"[0-9a-f]{64}")
SYSTEM = re.compile(r"[a-z0-9_-]{1,32}")


def token(entry):
    return hashlib.sha256(entry.key.encode()).hexdigest()


def pair(entries, remote, local):
    rows = {token(row): row for row in entries}
    if len(rows) != len(entries):
        raise ValueError("Ambiguous live catalog")
    cloud, usb = rows.get(remote), rows.get(local)
    if (cloud is None or usb is None or cloud.source != "cloud"
            or not usb.source.startswith("usb-") or cloud.system != usb.system
            or not usb.available or cloud.key.startswith("np-")):
        return None
    return cloud, usb


def projection(entries, aliases):
    """Keep the Cloud marker/personal namespace, not a second USB FileData."""
    rows = tuple(entries)
    hidden, changed = set(), {}
    for remote, local in aliases:
        match = pair(rows, remote, local)
        if match:
            cloud, usb = match
            hidden.add(usb.key)
            from library import ART_FIELDS, TEXT_FIELDS
            fields = {k: v for k, v in usb.metadata if k in TEXT_FIELDS or k in ART_FIELDS}
            fields.update(cloud.metadata)
            changed[cloud.key] = replace(cloud, metadata=tuple(fields.items()), display_source="usb")
    return tuple(changed.get(row.key, row) for row in rows if row.key not in hidden)


def resolve(entries, selected, aliases):
    """Only freshly proved broker aliases can redirect a launch."""
    for remote, local in aliases:
        if selected == remote:
            match = pair(entries, remote, local)
            if match:
                return match[1], match[0]
    return None, None


def origin_row(system, token, source, status=""):
    if (not SYSTEM.fullmatch(system) or not TOKEN.fullmatch(token)
            or (source, status) not in {("usb", ""), ("cloud", ""),
                                        ("cloud", "native-hold")}):
        raise ValueError("Invalid live origin")
    return dict(system=system, token=token, source=source, status=status)



def require_external_route(entry, credential):
    """Report an unavailable prior USB owner, not a launch authority.

    The caller already resolved verified aliases. A Cloud fallback uses its
    own internal workspace and never writes to the former USB namespace.
    """
    return bool(entry.source == "cloud" and credential is not None
                and token(entry) in credential.get("external_state_required", ()))
