"""Adapt the pinned gaming-mixed view to the established C13 projection."""

import json
from pathlib import Path
import socket
from types import SimpleNamespace

from r13.gaming_mixed import IDENTIFIER, MAX_VIEW, matches
from r13.gaming_v1 import uuid_text
from r13.storage import IDENTITY
from r14.library import SYSTEM

VIEW = Path("/run/credentials/masqelec-retro-frontend.service/mixed-catalog")
SOCKET_CREDENTIAL = VIEW.with_name("mixed-socket")
TEXT = {"description": "desc", "genre": "genre", "developer": "developer", "publisher": "publisher",
        "players": "players", "region": "region", "language": "lang"}


def xml_text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and all(c in "\t\r\n" or 32 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD
                    or 0x10000 <= ord(c) <= 0x10FFFF for c in value))


def frontend_view(pinned):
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
            metadata = {target: fields[name] for name, target in TEXT.items()
                        if xml_text(fields.get(name), 4096)}
            playable = system == "gba" and row["strategy"] == "LOCAL_PREPARATION"
            label = "GamingCloud" if playable else "GamingCloud · pendiente de ejecución"
            systems[system][game] = {"title": f"{title} ({label})", "metadata": metadata,
                                     "strategy": row["strategy"], "availability": row["availability"]}
    return {"library": pinned.library, "systems": systems}


def load_view(path=VIEW):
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
    systems = {system: {"games": games} for system, games in document["systems"].items()}
    return SimpleNamespace(library=document["library"], systems=systems, directory=path.parent)


def launch_selection(token):
    from r15.usb_persistence import frame

    with SOCKET_CREDENTIAL.open("rb") as stream:
        credential = json.loads(stream.read(4097))
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(4)
        peer.connect(credential["socket"])
        with peer.makefile("rwb") as stream:
            frame(stream, {"secret": credential["secret"], "token": token})
            peer.settimeout(None)
            return 0 if frame(stream) == {"ok": True} else 2
