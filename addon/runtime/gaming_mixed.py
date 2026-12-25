"""EmuELEC consumer for Cloud gaming-mixed/1 at ee348cc."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

from gaming_v1 import ProtocolError, unique_object, uuid_text
from direct_content import EXTENSION, validate_offer, valid_hash

VERSION = "gaming-mixed/1"
HISTORICAL_RECOVERY = "historical-recovery/1"
HISTORICAL_RESOURCES = {
    key: "ABSENT" for key in ("mixed_reservation", "mixed_view", "technical_pins",
                              "editorial_pins", "projection")
}
MAX_ROM = 64 * 1024 * 1024
MAX_VIEW = 32 * 1024 * 1024
MAX_IMAGE = 8 * 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,48}")
SHA256 = re.compile(r"[a-f0-9]{64}")
VIEW_KEYS = ("library", "generation", "platforms")
STORAGE = {"OFFLINE", "MOUNT_UNAVAILABLE", "UNVERIFIED"}
STRATEGIES = {
    ("LOCAL_PREPARATION", "UNVERIFIED"),
    ("REMOTE_READ", "PROJECTION_UNAVAILABLE"),
    ("REMOTE_READ", "UNVERIFIED"),
    (None, "PREPARATION_UNSUPPORTED"),
}
RESERVE_KEYS = ("library", "generation", "system", "game", "reservation")


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def expires(value, now, max_age):
    return type(value) in (int, float) and now < value <= now + max_age


def canonical(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                       separators=(",", ":")) + "\n").encode()


def parse_view(response, now, *, extended=False):
    if (response.get("result") != "OK" or not uuid_text(response.get("library"))
            or not matches(SHA256, response.get("generation")) or not matches(SHA256, response.get("digest"))
            or response.get("storage") not in STORAGE or not expires(response.get("expires_at"), now, 43200)
            or not isinstance(response.get("platforms"), dict)):
        raise ProtocolError("Vista Cloud no verificada")
    body = {key: response[key] for key in VIEW_KEYS}
    if hashlib.sha256(canonical(body)).hexdigest() != response["digest"]:
        raise ProtocolError("La vista Cloud no coincide con su digest")
    for system, games in body["platforms"].items():
        if not matches(IDENTIFIER, system) or not isinstance(games, dict):
            raise ProtocolError("Plataforma Cloud inválida")
        for game, row in games.items():
            if (not matches(IDENTIFIER, game) or not isinstance(row, dict)
                    or set(row) != ({"metadata", "images", "strategy", "availability",
                                    "format", "romset", "content_set"} if extended else
                                   {"metadata", "images", "strategy", "availability"})
                    or (extended and (not isinstance(row["format"], str)
                        or not matches(IDENTIFIER, row["format"])
                        or (row["romset"] is not None and not matches(IDENTIFIER, row["romset"]))
                        or type(row["content_set"]) is not bool
                        or (row["content_set"] and row["romset"] is not None
                            and row["strategy"] not in (None, "REMOTE_READ"))))
                    or not isinstance(row["metadata"], dict) or not isinstance(row["images"], dict)
                    or not isinstance(row["metadata"].get("title"), str) or not row["metadata"]["title"].strip()
                    or not any(row["strategy"] == strategy and row["availability"] == state
                               for strategy, state in STRATEGIES)):
                raise ProtocolError("Entrada Cloud inválida")
    return PinnedView(body["library"], body["generation"], response["expires_at"], body["platforms"],
                      response["storage"], extended)


@dataclass(frozen=True)
class PinnedView:
    library: str
    generation: str
    expires_at: float
    platforms: dict
    storage: str
    direct: bool = False

    def selection(self, system, game, now):
        if now >= self.expires_at:
            raise ProtocolError("El catálogo Cloud ha caducado")
        row = self.platforms.get(system, {}).get(game, {})
        if system == "ports" or (row.get("strategy"), row.get("availability")) not in {
                ("LOCAL_PREPARATION", "UNVERIFIED"), ("REMOTE_READ", "UNVERIFIED")}:
            raise ProtocolError("El juego Cloud aún no admite preparación local")
        return dict(zip(RESERVE_KEYS, (self.library, self.generation, system, game, str(uuid4()))))


class Mixed:
    def __init__(self, exchange, boot, session, *, clock=time.monotonic):
        if not uuid_text(boot) or not uuid_text(session):
            raise ValueError("Identidad de sesión gaming-mixed inválida")
        self.exchange = exchange
        self.boot = boot
        self.session = session
        self.clock = clock
        self.preparation = ()
        self.direct_content = False
        self.direct_limits = None

    def call(self, operation, *, timeout=None, **fields):
        if timeout is None:
            timeout = (30 if operation in {"open", "view", "image"} else
                       20 if operation in {"prepare", "handoff", "attach", "release",
                                           "cancel", "reconcile"} else 2)
        identity = {} if operation == "capabilities" else {"boot": self.boot, "session": self.session}
        if operation in {"open", "view"} and self.direct_content:
            fields["extensions"] = [EXTENSION]
        request = {"version": VERSION, "operation": operation, **identity, **fields}
        try:
            raw = self.exchange(canonical(request), timeout)
            limit = {"open": MAX_VIEW, "view": MAX_VIEW,
                     "image": (MAX_IMAGE + 2) // 3 * 4 + 16384}.get(operation, 65536 if self.direct_content and operation == "handoff" else 16384)
            if not isinstance(raw, bytes) or not 0 < len(raw) <= limit:
                raise ValueError("Invalid mixed response size")
            data = json.loads(raw, object_pairs_hook=unique_object)
            if (not isinstance(data, dict) or data.get("version") != VERSION
                    or not isinstance(data.get("result"), str)):
                raise ValueError("Invalid mixed response")
        except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as error:
            raise ProtocolError("Controlador gaming-mixed sin verificar") from error
        return data

    def reconcile_historical(self, historical_boot, reservation):
        """Negotiate on each attempt; never fall back to ordinary release/reconcile."""
        if (not uuid_text(historical_boot) or historical_boot == self.boot
                or not uuid_text(reservation)):
            raise ProtocolError("Identidad histórica gaming-mixed inválida")
        caps = self.call("capabilities", extensions=[HISTORICAL_RECOVERY])
        if caps.get("result") != "OK" or caps.get("extensions") != [HISTORICAL_RECOVERY]:
            raise ProtocolError("Cloud no acredita historical-recovery/1",
                                code="HISTORICAL_RECOVERY_UNAVAILABLE")
        response = self.call("reconcile", historical_boot=historical_boot,
                             reservation=reservation, extensions=[HISTORICAL_RECOVERY])
        expected = {"version": VERSION, "result": "RECOVERED", "boot": self.boot,
                    "historical_boot": historical_boot, "session": self.session,
                    "reservation": reservation, "mode": "NORMAL",
                    "resources": HISTORICAL_RESOURCES}
        if any(response.get(key) != value for key, value in expected.items()):
            raise ProtocolError("Cloud no acredita la recuperación histórica",
                                code="HISTORICAL_RECOVERY_UNVERIFIED")

    def enabled(self):
        response = self.call("capabilities", extensions=[EXTENSION])
        valid = (response["result"] == "OK" and type(response.get("gaming")) is int
                and response["gaming"] == 1 and response.get("capabilities") == [VERSION]
                and isinstance(response.get("preparation"), list)
                and any(s in response["preparation"] for s in ("REMOTE_READ", "LOCAL_PREPARATION")))
        if response.get("result") == "BLOCKED":
            response = self.call("capabilities")
            valid = (response["result"] == "OK" and type(response.get("gaming")) is int
                     and response["gaming"] == 1 and response.get("capabilities") == [VERSION]
                     and isinstance(response.get("preparation"), list)
                     and any(x in response["preparation"] for x in
                             ("REMOTE_READ", "LOCAL_PREPARATION")))
        elif valid and response.get("extensions") != [EXTENSION]:
            # An old provider may ignore unknown fields. Reopen without extension.
            response = self.call("capabilities")
            valid = (response["result"] == "OK" and type(response.get("gaming")) is int
                     and response["gaming"] == 1 and response.get("capabilities") == [VERSION]
                     and isinstance(response.get("preparation"), list)
                     and any(x in response["preparation"] for x in
                             ("REMOTE_READ", "LOCAL_PREPARATION")))
        if valid and "extensions" in response:
            limits = response.get("limits")
            if (response["extensions"] != [EXTENSION] or not isinstance(limits, dict)
                    or set(limits) != {"resources", "technical_bytes", "descriptor_bytes"}
                    or any(type(limits[k]) is not int or limits[k] != expected
                           for k, expected in (("resources", 32),
                                               ("technical_bytes", 33554432),
                                               ("descriptor_bytes", 262144)))):
                raise ProtocolError("Capacidad direct-content/1 no acreditada")
            self.direct_content, self.direct_limits = True, limits
        self.preparation = tuple(response["preparation"]) if valid else ()
        return valid

    def open(self):
        try:
            return parse_view(self.call("open"), self.clock(), extended=self.direct_content)
        except (TypeError, ValueError, OverflowError, RecursionError) as error:
            raise ProtocolError("Vista Cloud inválida") from error

    def prepared(self, response, selection, result="PREPARED"):
        if (response.get("result") != result or response.get("boot") != self.boot
                or response.get("session") != self.session
                or any(response.get(key) != selection[key] for key in RESERVE_KEYS)
                or response.get("strategy") not in {"LOCAL_PREPARATION", "REMOTE_READ"}
                or not expires(response.get("expires_at"), self.clock(), 120)
                or type(response.get("bytes")) is not int or response["bytes"] <= 0
                or (response["strategy"] == "LOCAL_PREPARATION" and
                    (response["bytes"] > MAX_ROM or not matches(SHA256, response.get("sha256"))))):
            raise ProtocolError("Reserva Cloud no acreditada")
        if response.get("content_set") is True:
            if (not self.direct_content or response["strategy"] != "REMOTE_READ"
                    or not valid_hash(response.get("content_digest"))):
                raise ProtocolError("Conjunto Cloud sin negociación")
            return response["bytes"], None, response["content_digest"]
        if "content_set" in response or "content_digest" in response:
            raise ProtocolError("Respuesta Cloud con extensión inesperada")
        return response["bytes"], response["sha256"] if response["strategy"] == "LOCAL_PREPARATION" else None

    def offered(self, response, selection, expected, cache, *, row=None):
        if self.prepared(response, selection, "OFFERED") != expected:
            raise ProtocolError("La oferta cambió el contenido preparado")
        if len(expected) == 3:
            if (not self.direct_content or row is None or
                    row.get("content_set") is not True):
                raise ProtocolError("Oferta Cloud no vinculada a vista RC5")
            return validate_offer(response, system=selection["system"],
                                  fmt=row["format"], romset=row["romset"],
                                  prepared_bytes=expected[0], content_digest=expected[2],
                                  limits=self.direct_limits)
        if expected[1] is None:
            from remote_content import remote_path
            if self.direct_content:
                if (row is None or row.get("content_set") is not False
                        or row.get("strategy") != "REMOTE_READ" or not row.get("format")):
                    raise ProtocolError("Oferta simple no vinculada a vista RC5")
                return remote_path(response.get("source"), selection["system"],
                                   extended_format=row["format"])
            return remote_path(response.get("source"), selection["system"])
        source = cache / expected[1]
        if response.get("source") != str(source):
            raise ProtocolError("La oferta no apunta al objeto de caché autorizado")
        return Path(source)
