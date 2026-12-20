"""Persist the MASTER's path-free inventory work list, independently of providers."""
import os
from pathlib import Path
import subprocess

from c13_incremental import (decode, game_id, hex_digest, read_file, require_master, ROWS_LIMIT,
                             INBOX, marker, existing_generation, validate_ack)
from gaming_mixed import canonical
from gaming_v1 import uuid_text
from profile_storage import CONTROL, USERDATA, atomic_write, control_lock, idle
from scraper_service import PLATFORMS

LIMIT = 16 * 1024**2
QUEUE = USERDATA / "scraper" / "queue"


def missing(row):
    # Only required editorial enrichment. Optional fields are not a reason
    # to repeatedly scrape an otherwise enriched game.
    return (not row["description"].strip() or "cover" not in row["images"])


def validate_state(state):
    if (not isinstance(state, dict) or set(state) != {"schema", "library", "generation", "revision", "jobs"}
            or type(state["schema"]) is not int or state["schema"] != 1
            or not uuid_text(state["library"]) or not hex_digest(state["generation"])
            or type(state["revision"]) is not int or state["revision"] < 1
            or not isinstance(state["jobs"], dict) or len(state["jobs"]) > ROWS_LIMIT):
        raise ValueError("Invalid editorial work list")
    for key, job in state["jobs"].items():
        if (not game_id(key) or not isinstance(job, dict)
                or not {"resource_revision", "status"} <= set(job) <= {"resource_revision", "status", "attempts", "retry_after"}
                or type(job.get("attempts", 0)) is not int or not 0 <= job.get("attempts", 0) <= 5
                or type(job.get("retry_after", 0)) is not int or job.get("retry_after", 0) < 0
                or not hex_digest(job["resource_revision"])
                or job["status"] not in ("PENDING", "NO_MATCH", "REVIEW", "COMPLETE")):
            raise ValueError("Invalid editorial work item")
    return state


def refresh(view, prior=None):
    if prior is not None:
        validate_state(prior)
        if (prior["library"] != view.library or view.revision < prior["revision"]
                or (view.revision == prior["revision"] and view.generation != prior["generation"])):
            raise ValueError("Editorial inventory moved backwards or changed identity")
    jobs = {}
    counts = {"pending": 0, "review": 0, "no_match": 0, "complete": 0, "without_revision": 0,
              "unsupported": 0}
    old = prior["jobs"] if prior else {}
    for key, row in view.games.items():
        revision = row.get("resource_revision")
        if not hex_digest(revision):
            counts["without_revision"] += 1
            continue
        if row["platform"] not in PLATFORMS:
            counts["unsupported"] += 1
            continue
        previous = old.get(key)
        if previous is not None and previous["resource_revision"] == revision:
            status = previous["status"]
            if not missing(row):
                status = "COMPLETE"
        elif missing(row):
            status = "PENDING"
        else:
            status = "COMPLETE"
        jobs[key] = {**(previous if previous and previous["resource_revision"] == revision else {}),
                     "resource_revision": revision, "status": status}
        counts[status.lower()] += 1
    state = {"schema": 1, "library": view.library, "revision": view.revision,
             "generation": view.generation, "jobs": jobs}
    return validate_state(state), counts


def reconcile_ack(state, batch, ack):
    # The ACK has already been checked against the exact immutable batch.
    # A changed or removed game must never inherit an old completion.
    for key, result in ack["games"].items():
        job = state["jobs"].get(key)
        if job is None or job["resource_revision"] != batch["games"][key]["resource_revision"]:
            continue
        if result in ("APPLIED", "UNCHANGED"):
            job["status"] = "COMPLETE"
        elif job["status"] != "COMPLETE":
            job["status"] = "REVIEW"


def current_ack(inbox, library):
    pending = marker(inbox / "ready-v2.json")
    if pending is None:
        return None
    try:
        raw = read_file(inbox / "ack-v2.json")
    except FileNotFoundError:
        return None
    # A previous ACK may remain while the next marker is pending.
    previous = decode(raw)
    if not isinstance(previous, dict):
        raise ValueError("Invalid editorial ACK")
    if previous.get("sha256") != pending:
        raise ValueError("Editorial ACK does not match pending delivery")
    batch = existing_generation(inbox, pending)
    ack = validate_ack(raw, pending, batch)
    return (batch, ack) if batch["library"] == library else None


def update_file(directory, view, receipt=None):
    # Each library has its own queue. No paths or credentials in its contents.
    if not uuid_text(view.library):
        raise ValueError("Invalid library")
    path = directory / (view.library + ".json")
    try:
        prior = decode(read_file(path, LIMIT))
    except FileNotFoundError:
        prior = None
    state, counts = refresh(view, prior)
    if receipt is not None:
        reconcile_ack(state, *receipt)
        for status in ("pending", "complete", "review", "no_match"):
            counts[status] = sum(job["status"].lower() == status for job in state["jobs"].values())
    raw = canonical(state)
    if len(raw) > LIMIT:
        raise ValueError("Editorial queue exceeds local limit")
    if state != prior:
        atomic_write(path, raw)
    return counts


def refresh_master():
    """Explicit Kodi maintenance action, not called in frontend or game launch."""
    from cloud_navigation import Navigation
    from gaming_v1 import installed_command
    from path_trust import TrustedTree
    from scraper_credentials import prepare_directory
    import stat

    root = Path("/storage/.kodi/addons/service.cloud.masqelec")

    def call(*args, **kwargs):
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=10, **kwargs)

    # Same lock as the supervisor; do not create or alter any Gaming journal.
    try:
        CONTROL.mkdir(mode=0o700)
    except FileExistsError:
        pass
    with control_lock(CONTROL):
        idle(call)
        command = installed_command(root, navigation=True)
        require_master(command)
        view = Navigation(command, decode(command("view")))
        require_master(command)
        prepare_directory()
        QUEUE.mkdir(mode=0o700, exist_ok=True)
        with TrustedTree(QUEUE, ()).open() as (fd, _):
            if stat.S_IMODE(os.fstat(fd).st_mode) != 0o700:
                raise PermissionError("Editorial queue directory is not private")
            receipt = None
            if os.path.lexists(INBOX):
                with TrustedTree(INBOX, ()).open():
                    receipt = current_ack(INBOX, view.library)
            return update_file(QUEUE, view, receipt)
