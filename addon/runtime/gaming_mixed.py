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
from direct_content import ARCADE, EXTENSION, validate_offer, valid_hash
import arcade_cache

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
    def __init__(self, exchange, boot, session, *, clock=time.monotonic, view_exchange=None, running_exchange=None):
        if not uuid_text(boot) or not uuid_text(session):
            raise ValueError("Identidad de sesión gaming-mixed inválida")
        self.exchange = exchange
        self.view_exchange = view_exchange
        self.running_exchange = running_exchange
        self.boot = boot
        self.session = session
        self.clock = clock
        self.preparation = ()
        self.direct_content = False
        self.direct_limits = None
        self.arcade_cache = False

    def call(self, operation, *, timeout=None, single_status=False, **fields):
        if timeout is None:
            timeout = (30 if operation in {"open", "view", "image"} else
                       20 if operation in {"prepare", "handoff", "attach", "release",
                                           "cancel", "reconcile"} else 2)
        identity = {} if operation == "capabilities" else {"boot": self.boot, "session": self.session}
        if operation in {"open", "view"} and self.direct_content and "extensions" not in fields:
            fields["extensions"] = [EXTENSION, arcade_cache.EXTENSION] if self.arcade_cache else [EXTENSION]
        request = {"version": VERSION, "operation": operation, **identity, **fields}
        try:
            if self.view_exchange is not None and operation in {"open", "view"}:
                # The concrete IPC Gateway already bounded and strictly decoded
                # the envelope, including duplicate keys and nonfinite numbers.
                data = self.view_exchange(canonical(request), timeout)
            else:
                exchange = self.running_exchange if single_status else self.exchange
                if exchange is None:
                    raise ProtocolError("Running status lane unavailable", code="PROTOCOL_UNAVAILABLE")
                raw = exchange(canonical(request), timeout)
                limit = {"open": MAX_VIEW, "view": MAX_VIEW,
                         "image": (MAX_IMAGE + 2) // 3 * 4 + 16384}.get(operation, 65536 if self.direct_content and operation == "handoff" else 16384)
                if not isinstance(raw, bytes) or not 0 < len(raw) <= limit:
                    raise ValueError("Invalid mixed response size")
                data = json.loads(raw, object_pairs_hook=unique_object,
                                  parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
            if (not isinstance(data, dict) or data.get("version") != VERSION
                    or not isinstance(data.get("result"), str)):
                raise ValueError("Invalid mixed response")
        except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as error:
            raise ProtocolError("Controlador gaming-mixed sin verificar") from error
        if operation in {"open", "view"} and self.arcade_cache and fields.get("extensions") == [EXTENSION, arcade_cache.EXTENSION] and data.get("extensions") != [EXTENSION, arcade_cache.EXTENSION]:
            raise ProtocolError("La vista Cloud no conserva arcade-cache/1")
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
        # Negotiate before opening the pinned view. An explicitly accepted but
        # malformed capability is a failure, never an excuse to downgrade.
        self.direct_content, self.arcade_cache, self.direct_limits = False, False, None
        self.preparation = ()
        base_limits = {"resources": 32, "technical_bytes": 33554432,
                       "descriptor_bytes": 262144}
        for requested in ([EXTENSION, arcade_cache.EXTENSION], [EXTENSION], []):
            response = self.call("capabilities", **({"extensions": requested} if requested else {}))
            valid = (response["result"] == "OK" and type(response.get("gaming")) is int
                     and response["gaming"] == 1 and response.get("capabilities") == [VERSION]
                     and isinstance(response.get("preparation"), list)
                     and any(x in response["preparation"] for x in
                             ("REMOTE_READ", "LOCAL_PREPARATION")))
            unsupported = (response["result"] == "BLOCKED" and response.get("reason") in {
                "CONTROLLER_UNVERIFIED", "INVALID_OPERATION", "INVALID_REQUEST",
                "EXTENSION_UNSUPPORTED", "UNSUPPORTED_EXTENSION", "UNKNOWN_EXTENSION"})
            if requested and (unsupported or valid and response.get("extensions") != requested):
                # Old controllers may reject or ignore the extension. Never
                # infer acceptance from a partial echo.
                advertised = response.get("extensions", [])
                if not isinstance(advertised, list) or arcade_cache.EXTENSION in advertised:
                    raise ProtocolError("Negociación arcade-cache/1 incoherente")
                continue
            if not valid:
                return False
            if requested:
                cache = arcade_cache.EXTENSION in requested
                expected = {**base_limits, **(arcade_cache.LIMITS if cache else {})}
                limits = response.get("limits")
                if (not isinstance(limits, dict) or set(limits) != set(expected)
                        or any(type(limits[k]) is not int or limits[k] != v for k, v in expected.items())
                        or cache and (response.get("cache_root") != str(arcade_cache.CACHE_ROOT)
                                      or "REMOTE_READ" not in response["preparation"])):
                    raise ProtocolError("Capacidad direct-content/1 no acreditada")
                self.direct_content, self.arcade_cache = True, cache
                self.direct_limits = base_limits
            elif "extensions" in response:
                raise ProtocolError("Extensión Cloud no solicitada")
            self.preparation = tuple(response["preparation"])
            return True
        return False

    def cache_selection(self, selection):
        return self.arcade_cache and selection.get("system") in ARCADE

    def verify_identity(self, response, selection):
        if (response.get("boot") != self.boot or response.get("session") != self.session
                or any(response.get(key) != selection[key] for key in RESERVE_KEYS)):
            raise ProtocolError("Identidad de preparación arcade distinta de la reserva")

    def progress(self, response, selection, *, expected_digest=None):
        self.verify_identity(response, selection)
        if (not self.cache_selection(selection)
                or response.get("result") not in {"PREPARING", "CANCELLING"}
                or response.get("strategy", "REMOTE_READ") != "REMOTE_READ"
                or response.get("cache_digest") != expected_digest):
            raise ProtocolError("Estado de preparación arcade no acreditado")
        return arcade_cache.validate_progress(response.get("progress"))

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
                or (not (self.cache_selection(selection) and result == "RUNNING")
                    and not expires(response.get("expires_at"), self.clock(), 120))
                or (self.cache_selection(selection) and result == "RUNNING"
                    and (type(response.get("expires_at")) not in (int, float)
                         or not 0 < response["expires_at"] < float("inf")))
                or type(response.get("bytes")) is not int or response["bytes"] <= 0
                or (response["strategy"] == "LOCAL_PREPARATION" and
                    (response["bytes"] > MAX_ROM or not matches(SHA256, response.get("sha256"))))):
            raise ProtocolError("Reserva Cloud no acreditada")
        if response.get("content_set") is True:
            if (not self.direct_content or response["strategy"] != "REMOTE_READ"
                    or not valid_hash(response.get("content_digest"))):
                raise ProtocolError("Conjunto Cloud sin negociación")
            if self.cache_selection(selection):
                if not valid_hash(response.get("cache_digest")):
                    raise ProtocolError("Falta cache_digest de la reserva arcade")
                return response["bytes"], None, response["content_digest"], response["cache_digest"]
            if "cache_digest" in response:
                raise ProtocolError("Caché arcade no negociada")
            return response["bytes"], None, response["content_digest"]
        if ("content_set" in response or "content_digest" in response or "cache_digest" in response
                or self.cache_selection(selection)):
            raise ProtocolError("Respuesta Cloud con extensión inesperada")
        return response["bytes"], response["sha256"] if response["strategy"] == "LOCAL_PREPARATION" else None

    def offered(self, response, selection, expected, cache, *, row=None):
        if self.prepared(response, selection, "OFFERED") != expected:
            raise ProtocolError("La oferta cambió el contenido preparado")
        if len(expected) in (3, 4):
            if (not self.direct_content or row is None or
                    row.get("content_set") is not True):
                raise ProtocolError("Oferta Cloud no vinculada a vista RC5")
            if len(expected) == 4:
                return arcade_cache.validate_cached_offer(
                    response, boot=self.boot, session=self.session, reservation=selection["reservation"],
                    digest=expected[3], system=selection["system"], fmt=row["format"],
                    romset=row["romset"], prepared_bytes=expected[0], content_digest=expected[2],
                    limits=self.direct_limits)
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
