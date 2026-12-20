"""Consume Cloud 2.3.38 gaming-navigation/1 without granting launch authority."""
import contextlib
from base64 import b64decode
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Event, Thread
from datetime import date

from gaming_mixed import MAX_IMAGE, SHA256, canonical, matches
from gaming_v1 import ProtocolError, installed_command, unique_object, uuid_text
from library import SYSTEM
from remote_content import FORMATS
from gaming_catalog import ART, EXTENSION, xml_text

VERSION = "gaming-navigation/1"
LIMIT = 8 * 1024**2
GAME = re.compile(r"gc-[a-f0-9]{32}")
EDITORIAL = {"genre": "genre", "developer": "developer", "publisher": "publisher",
             "players": "players", "region": "region", "language": "lang"}
OPTIONAL = set(EDITORIAL) | {"resource_revision", "release_date", "rating"}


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


class Navigation:
    def __init__(self, command, response):
        self.command = command
        if response.get("version") != VERSION or response.get("result") != "OK":
            raise ProtocolError("Vista de navegación Cloud no disponible")
        if response.get("storage") not in {"OFFLINE", "MOUNT_UNAVAILABLE", "UNVERIFIED"}:
            raise ValueError("Estado de navegación inválido")
        self.storage = response["storage"]
        view = response["view"]
        manifest, index = view["manifest"], view["index"]
        raw = canonical(index)
        if (set(view) != {"manifest", "index"}
                or set(manifest) != {"schema", "library", "revision", "bytes", "generation"}
                or set(index) != {"schema", "library", "games"}
                or manifest["schema"] != VERSION or index["schema"] != VERSION
                or not uuid_text(index["library"]) or manifest["library"] != index["library"]
                or type(manifest["revision"]) is not int or manifest["revision"] < 1
                or type(manifest["bytes"]) is not int or manifest["bytes"] != len(raw)
                or len(raw) > LIMIT or hashlib.sha256(raw).hexdigest() != manifest["generation"]
                or not isinstance(index["games"], dict) or len(index["games"]) > 85000):
            raise ValueError("Vista de navegación Cloud inválida")
        self.library, self.generation = index["library"], manifest["generation"]
        self.games = index["games"]
        for game, row in self.games.items():
            if (not matches(GAME, game) or not isinstance(row, dict)
                    or set(row) - OPTIONAL != {
                        "platform", "format", "title", "description", "images", "availability"}
                    or not matches(SYSTEM, row["platform"]) or not matches(SYSTEM, row["format"])
                    or not xml_text(row["title"], 256)
                    or not (row["description"] == "" or xml_text(row["description"], 4096))
                    or row["availability"] != "UNVERIFIED"
                    or not isinstance(row["images"], dict)
                    or not row["images"].keys() <= {"cover", "logo", "screenshot"}):
                raise ValueError("Entrada de navegación Cloud inválida")
            for image in row["images"].values():
                if (not isinstance(image, dict) or set(image) != {"bytes", "sha256", "type"}
                        or not matches(SHA256, image["sha256"])
                        or type(image["bytes"]) is not int or not 0 < image["bytes"] <= MAX_IMAGE
                        or image["type"] not in EXTENSION):
                    raise ValueError("Imagen de navegación Cloud inválida")

    @classmethod
    def open(cls, root):
        command = installed_command(root, navigation=True)
        return cls(command, json.loads(command("view"), object_pairs_hook=unique_object))

    def resolve(self, client, pinned, system, game):
        row = self.games.get(game)
        if not row or row["platform"] != system or row["format"] not in FORMATS.get(system, ()):
            return None
        remote = ("REMOTE_READ" in client.preparation and self.generation == pinned.generation
                  and self.library == pinned.library)
        if not remote and (system != "gba" or row["format"] != "gba"):
            return None
        response = json.loads(self.command("resolve", client.session, client.boot, system, game,
                                           self.generation), object_pairs_hook=unique_object)
        if (response.get("version") != VERSION or response.get("result") != "OK"
                or response.get("library") != pinned.library
                or response.get("generation") != pinned.generation
                or response.get("system") != system
                or not isinstance(response.get("game"), str)
                or (remote and response["game"] != game)):
            return None
        return response["game"]

    def document(self, directory, *, can_resolve=False, remote=False, allowed=None):
        systems, assets = {}, {}
        label = {"OFFLINE": "sin conexión", "MOUNT_UNAVAILABLE": "montaje no disponible",
                 "UNVERIFIED": "GamingCloud"}[self.storage]
        for game, row in self.games.items():
            system = row["platform"]
            metadata = editorial(row)
            if row["description"]:
                metadata["desc"] = row["description"]
            for name, image in row["images"].items():
                path = directory / (image["sha256"] + EXTENSION[image["type"]])
                metadata[ART[name]] = str(path)
                assets[path] = image
            strategy = ("REMOTE_READ" if remote and row["format"] in FORMATS.get(system, ()) else
                        "LOCAL_PREPARATION" if not remote and system == "gba" and row["format"] == "gba" else None)
            token = hashlib.sha256(f"{self.library}:{system}:{game}".encode()).hexdigest()
            if not can_resolve or (allowed is not None and token not in allowed):
                strategy = None
            status = "GamingCloud" if self.storage == "UNVERIFIED" else "GamingCloud · " + label
            if strategy is None and self.storage == "UNVERIFIED":
                status += " · ejecución no disponible"
            systems.setdefault(system, {})[game] = {
                "title": f'{row["title"]} ({status})',
                "metadata": metadata, "availability": "UNVERIFIED",
                "strategy": strategy,
            }
        return {"library": self.library, "systems": systems}, assets

    def images(self, assets, done):
        budget = 128 * 1024**2
        for target, image in assets.items():
            if done.is_set():
                return
            if image["bytes"] > budget:
                continue
            try:
                response = json.loads(self.command("image", image["sha256"]))
                if response.get("version") != VERSION or response.get("result") != "OK" or response.get("type") != image["type"]:
                    continue
                raw = b64decode(response.get("data", ""), validate=True)
                if (len(raw) == image["bytes"] and hashlib.sha256(raw).hexdigest() == image["sha256"]
                        and not done.is_set()):
                    # Publish only a complete verified image.
                    pending = target.with_suffix(".pending")
                    try:
                        pending.write_bytes(raw)
                        pending.chmod(0o444)
                        pending.replace(target)
                    finally:
                        pending.unlink(missing_ok=True)
                    budget -= len(raw)
            except (OSError, ValueError, RuntimeError, TypeError, subprocess.SubprocessError):
                continue

    @contextlib.contextmanager
    def projection(self, *, can_resolve=False, remote=False, allowed=None):
        with tempfile.TemporaryDirectory(prefix="masqelec-cloud-view-", dir="/run") as tmp:
            directory = Path(tmp)
            directory.chmod(0o755)
            doc, assets = self.document(directory, can_resolve=can_resolve, remote=remote, allowed=allowed)
            catalog = directory / "catalog.json"
            catalog.write_text(json.dumps(doc, ensure_ascii=False))
            catalog.chmod(0o444)
            done = Event()
            worker = Thread(target=self.images, args=(assets, done), daemon=True)
            worker.start()
            try:
                yield str(catalog)
            finally:
                done.set()
                worker.join(timeout=16)
