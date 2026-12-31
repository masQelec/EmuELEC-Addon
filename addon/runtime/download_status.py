# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only, session-bound storage publication by the existing supervisor."""
from contextlib import contextmanager
import os
import hashlib
from pathlib import Path
import tempfile
from threading import Event, Thread
import time
from xml.etree import ElementTree as XML

from download_storage import live_inventory
from download_view import destinations

MAX_VOLUMES = 64
MAX_DOCUMENT = 64 * 1024
INTERVAL = 2


def completion_generation(downloads):
    complete = sorted(row["id"] for row in downloads["jobs"] if row["phase"] == "COMPLETE")
    return hashlib.sha256("\n".join(complete).encode("ascii")).hexdigest()


def document(snapshot, *, observed, downloads=None, permitted=None, unavailable="unavailable", origins=()):
    """No mount paths, device nodes, credentials or installation authority."""
    if unavailable not in {"unavailable", "disabled", "usb-required"}:
        raise ValueError("Invalid conservative download state")
    root = XML.Element("storage", version="1", observed=str(observed),
                       status="unavailable" if snapshot is None else "ok",
                       downloads=unavailable if snapshot is not None else "unavailable")
    state = unavailable
    if downloads is not None:
        state = ("blocked" if not downloads["available"] else
                 "paused" if downloads["handoff_pending"] or downloads["mode"] != "CATALOG" else "pilot")
    if snapshot is not None:
        view = destinations(snapshot, transport_available=state == "pilot")
        if len(view["usb"]) > MAX_VOLUMES:
            raise ValueError("Too many download destinations")
        for volume in view["usb"]:
            XML.SubElement(root, "volume", id=volume["id"], filesystem=volume["filesystem"],
                           total=str(volume["total_bytes"]), used=str(volume["used_bytes"]),
                           free=str(volume["free_bytes"]), status=volume["status"],
                           readonly="1" if volume["readonly"] else "0",
                           candidate="1" if volume["id"] != "internal" and not volume["readonly"]
                           and (permitted is None or permitted(volume["id"])) else "0")
    if downloads is not None:
        # Only the trusted owner provides this projection. No credentials,
        # request identifiers from Cloud, paths or mutation permissions.
        from download_queue import MAX_JOBS
        # Keep the persistent journal intact, but show only the latest task per
        # exact content/destination. A live task outranks terminal history.
        from download_queue import TERMINAL
        current = {}
        for job in downloads["jobs"]:
            identity = (job.get("library"), job["game"], job.get("revision"), job["usb_uuid"])
            previous = current.get(identity)
            if previous is None or previous["phase"] in TERMINAL or job["phase"] not in TERMINAL:
                current[identity] = job
        # Terminal history stays in the durable owner journal. Completion still
        # changes the separately published generation used for catalog refresh.
        rows = tuple(job for job in current.values()
                     if job["phase"] not in {"COMPLETE", "CANCELLED"})
        root.set("completion", completion_generation(downloads))
        if len(rows) > MAX_JOBS:
            raise ValueError("Too many download jobs")
        root.set("downloads", state)
        for job in rows:
            XML.SubElement(root,"job",id=job["id"],game=job["game"],usb=job["usb_uuid"],token=job.get("token", ""),
                           phase=job["phase"],title=job.get("title", ""),total=str(job["total_bytes"]),done=str(job["done_bytes"]),
                           held="1" if job["held"] else "0",
                           cancel_requested="1" if job["cancel_requested"] else "0")
    if snapshot is not None:
        from live_origin import origin_row
        rows = (*origins, *((downloads or {}).get("origins", ())))
        if len(rows) > 129:
            raise ValueError("Too many live origin hints")
        for row in rows:
            XML.SubElement(root, "origin", **origin_row(**row))
    raw = XML.tostring(root, encoding="utf-8")
    if len(raw) > MAX_DOCUMENT:
        raise ValueError("Storage status exceeds limit")
    return raw


def publish(path, raw):
    # This file is ephemeral and root-owned. The sandbox only reads it.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fchmod(stream.fileno(), 0o444)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def refresh(path, observe, done, *, interval=INTERVAL, clock=time.time, downloads=None, permitted=None,
            unavailable="unavailable", origins=None, paused=None):
    inventory, inventory_at = None, float("-inf")
    while not done.is_set():
        if paused is not None and paused():
            inventory = None
            if done.wait(interval):
                return
            continue
        # Stamp at the START of observation, not after a slow device probe.
        observed = int(clock())
        try:
            if inventory is None or clock() - inventory_at >= 10:
                inventory_at = clock()
                inventory = observe()
            raw = document(inventory, observed=observed,
                           downloads=downloads() if downloads is not None else None, permitted=permitted,
                           unavailable=unavailable, origins=origins() if origins else ())
        except (OSError, ValueError, RuntimeError):
            inventory = None
            raw = document(None, observed=observed)
        if done.is_set():
            return
        try:
            publish(path, raw)
        except OSError:
            return
        if done.wait(interval):
            return


@contextmanager
def storage_status(*, protection, parent=Path("/run"), observe=None, downloads=None, permitted=None,
                   unavailable="unavailable", origins=None, paused=None):
    """Use a single existing supervisor thread; never mount or write USB.

    A slow/broken USB probe cannot delay frontend startup or session teardown.
    Old snapshots expire in the frontend; failures never enable selection.
    """
    if observe is None:
        observe = lambda: live_inventory(protection=protection)
    with tempfile.TemporaryDirectory(prefix="masqelec-storage-view-", dir=parent) as tmp:
        directory = Path(tmp)
        path = directory / "storage.xml"
        publish(path, document(None, observed=int(time.time())))
        directory.chmod(0o755)
        done = Event()
        worker = Thread(target=refresh, args=(path, observe, done), kwargs={"downloads":downloads,"permitted":permitted,"unavailable":unavailable,"origins":origins,"paused":paused}, daemon=True)
        worker.start()
        try:
            yield path
        finally:
            done.set()
            worker.join(timeout=0.25)
