"""Consume Cloud 2.3.38 gaming-navigation/1 without granting launch authority."""
import contextlib
from base64 import b64decode
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Event, Thread

from gaming_mixed import MAX_IMAGE, SHA256, canonical, matches
from gaming_v1 import ProtocolError, unique_object, uuid_text
from library import SYSTEM
from remote_content import FORMATS
from direct_content import engine as direct_engine
from gaming_catalog import ART, EXTENSION, EDITORIAL, editorial, xml_text, artwork_ready

VERSION = "gaming-navigation/1"
LIMIT = 8 * 1024**2
GAME = re.compile(r"gc-[a-f0-9]{32}")
OPTIONAL = set(EDITORIAL) | {"resource_revision", "release_date", "rating"}

def validate_manifest(manifest):
    if (not isinstance(manifest, dict)
            or set(manifest) != {"schema", "library", "revision", "bytes", "generation"}
            or manifest["schema"] != VERSION or not uuid_text(manifest["library"])
            or type(manifest["revision"]) is not int or not 1 <= manifest["revision"] <= 2**53-1
            or type(manifest["bytes"]) is not int or not 0 < manifest["bytes"] <= LIMIT
            or not matches(SHA256, manifest["generation"])):
        raise ValueError("Invalid navigation manifest")
    return manifest


class Navigation:
    def __init__(self, command, response, *, _committed=False):
        self.command = command
        self.media_ro = False
        self.offline_cache = False
        self.image_cache = None
        self.native_binding = None
        self.authenticated_native = None
        self.native_status_known = False
        self.native_status_revision = None
        self.native_admitted = None
        self.native_pending = None
        self.native_request_live = lambda: False
        self.native_owner_live = lambda: False
        if response.get("version") != VERSION or response.get("result") != "OK":
            raise ProtocolError("Vista de navegación Cloud no disponible")
        if response.get("storage") not in {"OFFLINE", "MOUNT_UNAVAILABLE", "UNVERIFIED"}:
            raise ValueError("Estado de navegación inválido")
        self.storage = response["storage"]
        view = response["view"]
        manifest, index = view["manifest"], view["index"]
        validate_manifest(manifest)
        if (set(view) != {"manifest", "index"}
                or set(index) != {"schema", "library", "games"}
                or manifest["schema"] != VERSION or index["schema"] != VERSION
                or not uuid_text(index["library"]) or manifest["library"] != index["library"]
                or not isinstance(index["games"], dict) or len(index["games"]) > 85000):
            raise ValueError("Vista de navegación Cloud inválida")
        self.library, self.generation = index["library"], manifest["generation"]
        self.revision = manifest["revision"]
        self._native_binding = dict(manifest)
        self.games = index["games"]
        # Only Cache.load_view may reuse a receipt for the exact private inode
        # previously validated by this code. Network responses always verify.
        if _committed:
            return
        raw = canonical(index)
        if len(raw) != manifest["bytes"] or hashlib.sha256(raw).hexdigest() != self.generation:
            raise ValueError("Navigation index digest/size mismatch")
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
    def open(cls, root=None, *, command=None):
        if command is None:
            from gaming_ipc import Gateway
            command = Gateway().navigation
        return cls(command, json.loads(command("view"), object_pairs_hook=unique_object))

    def native_catalog(self, gateway):
        """Authenticated sidecar inspection, not an entry or launch selection."""
        return gateway.native_catalog(dict(self._native_binding))

    def bind_native(self, gateway, *, cache=None):
        """Reuse only a locally signed sidecar matching this exact view."""
        from native_library import bind_catalog
        self.native_binding = None
        self.authenticated_native = None
        if self.native_status_known and self.native_status_revision is None:
            return self
        def check_revision(catalog):
            if (catalog is not None and self.native_status_known
                    and catalog.revision != self.native_status_revision):
                raise ValueError("Native sidecar status revision mismatch")
            return catalog
        if any(row["platform"] == "ports" and row["format"] == "native" for row in self.games.values()):
            catalog = None
            if cache is not None:
                try:
                    candidate = check_revision(cache.native(dict(self._native_binding)))
                    self.native_binding = bind_catalog(self, candidate)
                    catalog = candidate
                    print("R32 NATIVE_SIDECAR=CACHE_HIT", flush=True)
                except (OSError, ValueError, RuntimeError, TypeError, KeyError):
                    pass
            if catalog is None and gateway is not None:
                catalog = check_revision(self.native_catalog(gateway))
                self.native_binding = bind_catalog(self, catalog)
                if catalog is not None and cache is not None:
                    try:
                        cache.save_native(catalog)
                    except (OSError, ValueError):
                        print("R32 NATIVE_SIDECAR=CACHE_UNAVAILABLE", flush=True)
            self.authenticated_native = catalog
        return self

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

    def document(self, directory, *, can_resolve=False, remote=False, allowed=None,
                 pinned=None):
        systems, assets = {}, {}
        label = {"OFFLINE": "sin conexión", "MOUNT_UNAVAILABLE": "montaje no disponible",
                 "UNVERIFIED": ""}[self.storage]
        for game, row in self.games.items():
            system = row["platform"]
            native = system == "ports" and row["format"] == "native"
            if native and (self.native_binding is None or game != self.native_binding[0]):
                # No authenticated sidecar: do not expose an unsigned native
                # identity or a duplicate placeholder beside a verified USB.
                continue
            metadata = editorial(row)
            if row["description"]:
                metadata["desc"] = row["description"]
            for name, image in row["images"].items():
                if self.media_ro or self.image_cache is not None:
                    from media_ro import image_path
                    path = image_path(image["sha256"])
                else:
                    path = directory / (image["sha256"] + EXTENSION[image["type"]])
                metadata[ART[name]] = str(path)
                if not self.media_ro:
                    target = self.image_cache.media / path.name if self.image_cache is not None else path
                    assets[target] = image
            signed = pinned.platforms.get(system, {}).get(game, {}) if pinned else {}
            direct = bool(pinned is not None and pinned.direct)
            direct_ok = (direct and signed.get("format") == row["format"]
                         and signed.get("strategy") == "REMOTE_READ"
                         and signed.get("availability") == "UNVERIFIED"
                         and direct_engine(system, row["format"], signed.get("romset"),
                                           content_set=signed.get("content_set") is True) is not None)
            strategy = ("REMOTE_READ" if remote and
                        (direct_ok or not direct and row["format"] in FORMATS.get(system, ())) else
                        "LOCAL_PREPARATION" if not remote and system == "gba" and row["format"] == "gba" else None)
            token = hashlib.sha256(f"{self.library}:{system}:{game}".encode()).hexdigest()
            if not can_resolve or (allowed is not None and token not in allowed):
                strategy = None
            status = label
            if strategy is None and self.storage == "UNVERIFIED":
                if direct and signed.get("availability") == "PREPARATION_UNSUPPORTED":
                    reason = "faltan dependencias o política firmada de Cloud"
                elif direct and direct_engine(system, row["format"], signed.get("romset"),
                                              content_set=signed.get("content_set") is True) is None:
                    reason = "núcleo o ROMset no habilitado en EmuELEC"
                elif system not in FORMATS and not direct:
                    reason = "plataforma no habilitada en Cloud"
                elif row["format"] not in FORMATS.get(system, ()) and not direct:
                    reason = f'formato .{row["format"]} no habilitado en Cloud'
                elif not can_resolve:
                    reason = "sesión sin admisión Cloud"
                elif allowed is not None and token not in allowed:
                    reason = "juego no habilitado: núcleo no instalado o sin autorización"
                elif not remote and (system != "gba" or row["format"] != "gba"):
                    reason = "lectura remota no habilitada"
                else:
                    reason = "juego no habilitado en esta sesión"
                status = reason
            if system == "ports" and row["format"] == "native":
                from native_registry import native_identity
                proof = self.native_binding[1]
                native_token = (hashlib.sha256(native_identity(*proof).encode()).hexdigest()
                                if proof is not None else None)
                granted = self.native_admitted == game and self.native_owner_live()
                pending = self.native_pending == game and self.native_request_live()
                # REMOTE_READ here is the existing frontend request route,
                # not authority to reserve or open content.
                strategy = ("REMOTE_READ" if can_resolve and remote
                            and (granted or pending)
                            and allowed is not None and native_token in allowed else None)
                status = ("" if granted and strategy else "Se comprobará al iniciar" if strategy
                          else "Port nativo Cloud · sin conexión" if self.offline_cache
                          else "Port nativo Cloud · pendiente de homologación")
            systems.setdefault(system, {})[game] = {
                "title": row["title"], "status": status,
                "metadata": metadata, "availability": "UNVERIFIED",
                "strategy": strategy,
            }
            if native and self.native_binding[1] is not None:
                systems[system][game]["native_identity"] = list(self.native_binding[1])
        return {"library": self.library, "systems": systems}, assets

    def images(self, assets, done, paused=None):
        budget = 128 * 1024**2  # Legacy IPC fallback only.
        if self.image_cache is not None:
            try:
                budget = self.image_cache.media_remaining()
            except OSError:
                return
        for target, image in assets.items():
            if not artwork_ready(done, paused):
                return
            if self.image_cache is not None:
                try:
                    info = target.lstat()
                    # Files here are written only after digest verification by
                    # the root supervisor; the frontend receives a RO bind.
                    if (target.is_file() and not target.is_symlink()
                            and info.st_uid == os.geteuid()
                            and info.st_size == image["bytes"] and not info.st_mode & 0o222):
                        continue
                except OSError:
                    pass
            if image["bytes"] > budget or self.offline_cache:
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
    def projection(self, *, can_resolve=False, remote=False, allowed=None, paused=None,
                   pinned=None):
        with tempfile.TemporaryDirectory(prefix="masqelec-cloud-view-", dir="/run") as tmp:
            directory = Path(tmp)
            directory.chmod(0o755)
            doc, assets = self.document(directory, can_resolve=can_resolve, remote=remote, allowed=allowed,
                                        pinned=pinned)
            catalog = directory / "catalog.json"
            catalog.write_text(json.dumps(doc, ensure_ascii=False))
            catalog.chmod(0o444)
            done = Event()
            worker = None
            if assets and not self.offline_cache:
                worker = Thread(target=self.images, args=(assets, done, paused), daemon=True)
                worker.start()
            try:
                yield str(catalog)
            finally:
                done.set()
                if worker is not None:
                    worker.join(timeout=16)
