"""Present the existing verified frontend view to ES without another catalogue consumer."""
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

GENERATION = re.compile(r"[a-f0-9]{64}")


def active_generation(notification):
    with notification.open("rb") as stream:
        data = stream.read(4097)
    if len(data) > 4096:
        raise ValueError("Invalid Cloud generation state")
    state = json.loads(data)
    active = state.get("active")
    if set(state) != {"active", "accepted", "previous"} or not isinstance(active, str) or not GENERATION.fullmatch(active):
        raise ValueError("Invalid Cloud generation state")
    return active


def stage_available(frontend, notification, *, gaming_idle):
    """Call from the session coordinator. ES watches the local view alias."""
    if not gaming_idle():
        return "DEFERRED"
    try:
        generation = active_generation(notification)
    except FileNotFoundError:
        return "PENDING"
    root = Path(frontend.views)
    alias = root / "current"
    if alias.is_symlink() and os.readlink(alias) == generation and (root / generation).is_dir():
        return "UNCHANGED"
    try:
        view = frontend.open()  # Existing C13 adapter authenticates and materializes locally.
        still_active = active_generation(notification)
    except (OSError, ValueError):
        return "PENDING"
    if (view.generation != generation or view.directory != root / generation
            or view.directory.is_symlink() or still_active != generation or not gaming_idle()):
        return "DEFERRED"
    with TemporaryDirectory(dir=root, prefix=".switch-") as work:
        candidate = Path(work) / "current"
        candidate.symlink_to(generation)
        candidate.replace(alias)
        fd = os.open(root, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return "ACTIVATED"
