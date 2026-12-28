"""Adapt the pinned gaming-mixed view to the established C13 projection."""

import json
from base64 import b64decode
import hashlib
from datetime import date
import os
from pathlib import Path
import re
import socket
from types import SimpleNamespace

from gaming_mixed import IDENTIFIER, MAX_IMAGE, MAX_VIEW, SHA256, matches
from gaming_v1 import uuid_text
from storage import IDENTITY
from library import SYSTEM

VIEW = Path("/run/credentials/masqelec-retro-frontend.service/mixed-catalog")
SOCKET_CREDENTIAL = VIEW.with_name("mixed-socket")
EDITORIAL = {"genre": "genre", "developer": "developer", "publisher": "publisher",
             "players": "players", "region": "region", "language": "lang"}


def editorial(row):
    fields = {target: row[key] for key, target in EDITORIAL.items()
              if xml_text(row.get(key), 4096)}
    players = row.get("players")
    if type(players) is int and players > 0:
        fields["players"] = str(players)
    rating = row.get("rating")
    if type(rating) in (int, float) and 0 <= rating <= 1:
        fields["rating"] = str(rating)
    value = row.get("release_date")
    if isinstance(value, str):
        try:
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                fields["releasedate"] = date.fromisoformat(value).strftime("%Y%m%dT000000")
        except ValueError:
            pass
    return fields


# Cloud publishes semantic roles; ES/Iconic expects the screenshot in
# md_image, box art in md_thumbnail and wheel/logo in md_marquee.
# Semantic roles take precedence over historical aliases; literal ES
# field aliases retain their meaning. Do not reinterpret local gamelists.
ART = {"cover": "thumbnail", "screenshot": "image", "logo": "marquee",
       "boxart": "thumbnail", "image": "image", "thumbnail": "thumbnail",
       "marquee": "marquee", "fanart": "fanart", "titleshot": "titleshot"}
EXTENSION = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}


def xml_text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and all(c in "\t\r\n" or 32 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD
                    or 0x10000 <= ord(c) <= 0x10FFFF for c in value))


def frontend_view(pinned, images=None):
    systems = {}
    for system, games in pinned.platforms.items():
        if not SYSTEM.fullmatch(system):
            continue
        systems[system] = {}
        for game, row in games.items():
            fields = row["metadata"]
            title = fields["title"]
            if not IDENTITY.fullmatch(game) or not xml_text(title, 256):
                continue
            metadata = editorial(fields)
            if xml_text(fields.get("description"), 4096):
                metadata["desc"] = fields["description"]
            if images:
                metadata.update(images.get((system, game), {}))
            playable = system == "gba" and row["strategy"] == "LOCAL_PREPARATION"
            if playable:
                label = "pendiente de verificación"
            elif row["strategy"] == "REMOTE_READ":
                label = "lectura remota pendiente"
            elif row["strategy"] is None:
                label = "preparación no disponible"
            else:
                label = "motor pendiente"
            if pinned.storage == "OFFLINE":
                label += " · sin conexión"
            elif pinned.storage == "MOUNT_UNAVAILABLE":
                label += " · montaje no disponible"
            systems[system][game] = {"title": title, "status": label, "metadata": metadata,
                                     "strategy": row["strategy"], "availability": row["availability"]}
    return {"library": pinned.library, "systems": systems}


def load_view(path=None):
    if path is None:
        try:
            with VIEW.open("r", encoding="ascii") as credential:
                location = credential.read(129).strip()
        except FileNotFoundError:
            return None
        if not re.fullmatch(r"/run/masqelec-cloud-view-[a-z0-9_]{8}/catalog.json", location):
            raise ValueError("Ruta de la vista Cloud inválida")
        path = Path(location)
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_VIEW + 1)
    except FileNotFoundError:
        return None
    if len(data) > MAX_VIEW:
        raise ValueError("Vista Cloud demasiado grande")
    document = json.loads(data)
    if (not uuid_text(document["library"]) or not isinstance(document["systems"], dict)
            or any(not SYSTEM.fullmatch(system) or not isinstance(games, dict)
                   or any(not matches(IDENTIFIER, key) for key in games)
                   for system, games in document["systems"].items())):
        raise ValueError("Vista Cloud inválida")
    for games in document["systems"].values():
        for game in games.values():
            if not isinstance(game, dict):
                raise ValueError("Entrada Cloud inválida")
            status = game.get("status", "")
            if status != "" and not xml_text(status, 256):
                raise ValueError("Estado Cloud inválido")
    systems = {system: {"games": games} for system, games in document["systems"].items()}
    return SimpleNamespace(library=document["library"], systems=systems, directory=path.parent)


def image_index(pinned, directory):
    images, assets = {}, {}
    for system, games in pinned.platforms.items():
        for game, row in games.items():
            fields = {}
            for name, field in ART.items():
                descriptor = row["images"].get(name)
                if field in fields or not isinstance(descriptor, dict):
                    continue
                kind, size, digest = (descriptor.get(key) for key in ("type", "bytes", "sha256"))
                if (not isinstance(kind, str) or kind not in EXTENSION or type(size) is not int
                        or not 0 < size <= MAX_IMAGE or not matches(SHA256, digest)):
                    continue
                target = directory / (digest + EXTENSION[kind])
                fields[field] = str(target)
                assets.setdefault(target, (system, game, kind, size, digest))
            if fields:
                images[system, game] = fields
    return images, assets


def artwork_ready(done, paused=None):
    """Stop background artwork requests while an admitted game has priority."""
    while paused is not None and paused.is_set():
        if done.wait(0.25):
            return False
    return not done.is_set()


def publish_images(client, assets, done, paused=None):
    budget = 128 * 1024 * 1024
    for target, (system, game, kind, size, digest) in assets.items():
        if not artwork_ready(done, paused):
            return
        if size > budget:
            continue
        try:
            response = client.call("image", timeout=3, system=system, game=game, sha256=digest)
            if (response.get("result"), response.get("type"), response.get("sha256")) != ("OK", kind, digest):
                continue
            data = b64decode(response.get("data", ""), validate=True)
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest or done.is_set():
                continue
            pending = target.with_suffix(".pending")
            try:
                pending.write_bytes(data)
                pending.chmod(0o644)
                os.replace(pending, target)
            finally:
                pending.unlink(missing_ok=True)
            budget -= size
        except (OSError, ValueError, TypeError, RuntimeError):
            continue


def launch_selection(token, *, credential_path=SOCKET_CREDENTIAL):
    from usb_persistence import frame
    import time

    print(f"R20 SELECTION_REQUEST monotonic={time.monotonic():.3f}", flush=True)
    with credential_path.open("rb") as stream:
        credential = json.loads(stream.read(4097))
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(4)
        peer.connect(credential["socket"])
        with peer.makefile("rwb") as stream:
            frame(stream, {"secret": credential["secret"], "token": token})
            peer.settimeout(None)
            from arcade_progress import CancelInput, Display, ERRORS, MESSAGES, PHASES
            display = Display(Path(__file__).absolute().parents[1] / "resources")
            cancel = CancelInput(lambda: peer.sendall(b"C"))
            error_shown = False
            try:
                while True:
                    message = frame(stream)
                    if isinstance(message, dict) and set(message) == {"phase", "progress"}:
                        phase = message["phase"]
                        if phase not in MESSAGES:
                            raise ValueError("Fase gráfica arcade desconocida")
                        if phase in PHASES:
                            cancel.start()
                        else:
                            cancel.close()
                        display.show(phase, message["progress"])
                        if phase in {"HANDOFF", "LAUNCHING"}:
                            peer.sendall(b"A")
                        error_shown = phase in ERRORS
                        continue
                    if error_shown:
                        time.sleep(2)
                    return 0 if message == {"ok": True} else 2
            finally:
                cancel.close()
