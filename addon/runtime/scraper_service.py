"""Unix-socket transport for the existing ScreenScraper frontend parser."""

import hashlib
import hmac
from http.client import HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
from socketserver import UnixStreamServer
import ssl
import time
from urllib.parse import parse_qs, urlencode, urlsplit
from xml.etree import ElementTree as XML

API = "api.screenscraper.fr"
MEDIA = "www.screenscraper.fr"
SOCKET = Path("/run/masqelec-retro-scraper/scraper.sock")
CA_BUNDLE = "/etc/ssl/cacert.pem.system"
UNIT = "masqelec-retro-scraper.service"
CONFIG = Path("/storage/.kodi/userdata/addon_data/script.emuelec.masqelec/scraper/provider.json")
MAX_CATALOG = 128 * 1024
MAX_XML = 2 * 1024 * 1024
MAX_IMAGE = 8 * 1024 * 1024
TOKEN = re.compile(r"[a-f0-9]{64}")
PLATFORMS = {"nes": 3, "snes": 4, "gb": 9, "gbc": 10, "gba": 12, "megadrive": 1,
             "mastersystem": 2, "gamegear": 21, "psx": 57, "psp": 61, "arcade": 75, "fbneo": 75, "mame": 75, "mame2010": 75}
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}


def provider_config(raw):
    obj = json.loads(raw)
    if not isinstance(obj, dict) or set(obj) not in (
        {"devid", "devpassword"}, {"devid", "devpassword", "ssid", "sspassword"}
    ):
        raise ValueError("Invalid ScreenScraper credential fields")
    if any(not isinstance(value, str) or not value or len(value) > 160
           or any(ord(char) < 32 for char in value) for value in obj.values()):
        raise ValueError("Invalid ScreenScraper credential value")
    return obj


def eligible(entry):
    # Managed offline installations already have Cloud editorial metadata.
    return (entry.source.startswith("usb-") and not entry.readonly
            and entry.system in PLATFORMS
            and not any(re.fullmatch(r"gc-[0-9a-f]{64}", part) for part in entry.path.parts))


def games_for(entries, key_for):
    games = {}
    for entry in entries:
        if eligible(entry):
            games[key_for(entry)] = {"system": entry.system, "filename": entry.path.name}
    return games


class ProviderConnection(HTTPSConnection):
    """Connect to a checked DNS result and verify TLS for the fixed provider name."""

    def connect(self):
        for family, kind, proto, _, address in socket.getaddrinfo(
                self.host, 443, type=socket.SOCK_STREAM):
            peer = ipaddress.ip_address(address[0])
            if not peer.is_global or peer.is_multicast:
                continue
            with socket.socket(family, kind, proto) as sock:
                sock.settimeout(self.timeout)
                try:
                    sock.connect(address)
                except OSError:
                    continue
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
        raise OSError("ScreenScraper destination unavailable")


def fetch(host, path, limit, allowed_types):
    if host not in {API, MEDIA} or not path.startswith("/"):
        raise ValueError("Invalid provider request")
    connection = ProviderConnection(host, timeout=5, context=ssl.create_default_context(cafile=CA_BUNDLE))
    try:
        until = time.monotonic() + 16
        connection.request("GET", path, headers={"Accept": ", ".join(sorted(allowed_types)),
                                                 "User-Agent": "EmuELEC"})
        response = connection.getresponse()
        media = response.headers.get_content_type()
        if response.status != 200 or media not in allowed_types:
            raise OSError("ScreenScraper rejected the request")
        data = bytearray()
        while len(data) <= limit and time.monotonic() < until:
            block = response.read1(min(65536, limit + 1 - len(data)))
            if not block:
                return media, bytes(data)
            data.extend(block)
        raise OSError("ScreenScraper response exceeded the limit")
    finally:
        connection.close()


def image_path(value):
    parsed = urlsplit(value.replace("#screenscraperserveur#", "https://www.screenscraper.fr/"))
    if (parsed.scheme != "https" or parsed.netloc not in {API, MEDIA} or parsed.fragment
            or len(value) > 2048):
        raise ValueError("Unsupported ScreenScraper media URL")
    if (parsed.netloc == MEDIA and
            re.fullmatch(r"/medias/[0-9]+/[0-9]+/[A-Za-z0-9_.-]+\.(?:png|jpe?g|webp)", parsed.path, re.I)):
        if not parsed.query:
            return parsed.path
    if parsed.path == "/image.php":
        query = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=12)
        allowed = {"gameid", "media", "hd", "region", "num", "version", "maxwidth", "maxheight"}
        if (set(query) <= allowed and {"gameid", "media"} <= query.keys()
                and all(len(items) == 1 and re.fullmatch(r"[a-zA-Z0-9_-]{0,40}", items[0])
                        for items in query.values())
                and query["gameid"][0].isdigit()
                and not query["media"][0].lower().startswith(("video", "manual", "manuel", "pdf"))):
            return parsed.path + "?" + urlencode({key: items[0] for key, items in query.items()})
    if parsed.path in {"/api2/mediaServeur.php", "/api/mediaServeur.php"}:
        query = parse_qs(parsed.query, max_num_fields=20)
        game, media = query.get("jeuid", []), query.get("media", [])
        if len(game) == len(media) == 1 and game[0].isascii() and game[0].isdigit():
            kind = re.fullmatch(r"([a-zA-Z0-9_-]{1,40})(?:\(([a-zA-Z0-9_-]{1,12})\))?", media[0])
            if kind:
                return image_path("https://www.screenscraper.fr/image.php?" + urlencode({
                    "gameid": game[0], "media": kind[1], "region": kind[2] or "", "maxwidth": 1920,
                    "maxheight": 1080,
                }))
    raise ValueError("Only supported ScreenScraper image paths are allowed")


def verify_image(mime, data):
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


class Scraper:
    def __init__(self, credential, games, fetcher=fetch):
        self.credential = credential
        self.games = games
        self.fetch = fetcher
        self.media = {}
        self.next_request = 0

    def request(self, target):
        if len(target) > 2048:
            raise ValueError("Oversized scrape request")
        parsed = urlsplit(target)
        if parsed.scheme or parsed.netloc or parsed.fragment:
            raise ValueError("Invalid scrape route")
        _, action, token = parsed.path.split("/")
        if not TOKEN.fullmatch(token):
            raise ValueError("Invalid scrape token")
        if action == "game":
            return self.game(token, parsed.query)
        if action == "image" and not parsed.query:
            path, expiry = self.media[token]
            if expiry < time.monotonic():
                raise ValueError("Expired image request")
            self.throttle()
            mime, data = self.fetch(MEDIA, path, MAX_IMAGE, IMAGE_TYPES)
            if not verify_image(mime, data):
                raise ValueError("Invalid provider image")
            return mime, data
        raise ValueError("Unknown scrape route")

    def throttle(self):
        remaining = self.next_request - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        self.next_request = time.monotonic() + 0.5

    def game(self, token, query_string):
        game = self.games[token]
        query = parse_qs(query_string, max_num_fields=1)
        if query and (set(query) != {"q"} or len(query["q"]) != 1):
            raise ValueError("Unexpected search parameters")
        name = query.get("q", [game["filename"]])[0]
        if (not name or len(name.encode()) > 255 or
                any(ord(char) < 32 or char in "/\\" for char in name)):
            raise ValueError("Invalid ROM name")
        params = {**self.credential, "softname": "EmuELEC", "output": "xml",
                  "systemeid": str(PLATFORMS[game["system"]])}
        if query:
            operation = "jeuRecherche"
            params["recherche"] = name
        else:
            operation = "jeuInfos"
            params.update(romnom=name, romtype="rom")
        self.throttle()
        _, data = self.fetch(API, f"/api2/{operation}.php?" + urlencode(params),
                             MAX_XML, {"application/xml", "text/xml", "text/plain"})
        text = data.decode("utf-8-sig")
        if "<!DOCTYPE" in text.upper():
            raise ValueError("Unsafe provider response")
        root = XML.fromstring(text)
        if root.tag != "Data":
            raise ValueError("Invalid ScreenScraper data")
        now = time.monotonic()
        self.media = {key: pair for key, pair in self.media.items() if pair[1] > now}
        for parent in root.iter("medias"):
            for node in list(parent):
                try:
                    if node.get("format", "").lower() not in {"png", "jpg", "jpeg", "webp"}:
                        raise ValueError("Unsupported format")
                    if len(self.media) >= 4096:
                        raise ValueError("Image lease limit reached")
                    path = image_path(node.text or "")
                except ValueError:
                    parent.remove(node)
                    continue
                key = hashlib.sha256(path.encode()).hexdigest()
                self.media[key] = (path, now + 600)
                node.text = "http://localhost/image/" + key
        return "application/xml", XML.tostring(root, encoding="utf-8")


def editorial_lookup(credential, job, *, fetcher=fetch):
    import base64
    from datetime import date
    if (set(job) != {"system", "title"} or job["system"] not in PLATFORMS
            or not isinstance(job["title"], str) or not job["title"].strip()):
        raise ValueError("Invalid editorial search")
    token = "0" * 64
    scraper = Scraper(credential, {token: {"system": job["system"], "filename": job["title"]}}, fetcher)
    _, raw = scraper.request("/game/" + token + "?" + urlencode({"q": job["title"]}))
    root = XML.fromstring(raw)
    nodes = root.findall("./jeux/jeu") or root.findall("./jeu")

    def field(parent, path, limit, attribute=None, priorities=()):
        elements = parent.findall(path)
        if attribute:
            elements = sorted(elements, key=lambda x: priorities.index(x.get(attribute))
                              if x.get(attribute) in priorities else len(priorities))
        for node in elements:
            value = (node.text or "").strip()
            if value and len(value) <= limit and all(ord(c) >= 32 or c in "\r\n\t" for c in value):
                return value
        return None

    answers = []
    for node in nodes[:5]:
        identity = node.get("id", "")
        title = field(node, "noms/nom", 256, "region", ("eu","wor","us","ss","jp"))
        if not re.fullmatch(r"[0-9]{1,16}", identity) or not title:
            raise ValueError("Unidentified provider row")
        metadata = {"title": title}
        for key, path, limit, attr, order in (
            ("description", "synopsis/synopsis", 4096, "langue", ("es","en","wor")),
            ("genre", "genres/genre", 256, "langue", ("es","en")),
            ("developer", "developpeur", 256, None, ()),
            ("publisher", "editeur", 256, None, ()),
            ("release_date", "dates/date", 10, "region", ("eu","wor","us","jp"))):
            value = field(node, path, limit, attr, order)
            if value and key == "release_date":
                try:
                    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                        continue
                    date.fromisoformat(value)
                except ValueError:
                    continue
            if value:
                metadata[key] = value
        players = node.findtext("joueurs", "")
        if re.fullmatch(r"[1-9][0-9]{0,2}", players):
            metadata["players"] = int(players)
        note = node.findtext("note", "")
        if re.fullmatch(r"[0-9]{1,2}", note) and int(note) <= 20:
            metadata["rating"] = int(note) / 20
        answers.append({"provider_id": identity, "metadata": metadata, "cover": None})
    # Download a cover only for a single exact title; other candidates are
    # metadata-only until reviewed. No provider data is ever published here.
    if len(nodes) == len(answers) == 1 and answers[0]["metadata"]["title"].casefold() == job["title"].casefold():
        media = [n for n in nodes[0].findall("medias/media")
                 if n.get("type") in ("box-2D", "box-3D")]
        media.sort(key=lambda n: (n.get("type") != "box-2D", n.get("region") not in ("eu","wor")))
        if media:
            target = media[0].text or ""
            if re.fullmatch(r"http://localhost/image/[a-f0-9]{64}", target):
                mime, data = scraper.request(urlsplit(target).path)
                answers[0]["cover"] = {"type": mime, "data": base64.b64encode(data).decode("ascii")}
    return {"candidates": answers, "truncated": len(nodes) > 5}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(4)
        super().setup()

    def log_message(self, *_):
        pass

    def do_GET(self):
        supplied = self.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied.encode(), self.server.authorization):
            self.send_error(403)
            return
        try:
            media, data = self.server.scraper.request(self.path)
        except (ValueError, KeyError, XML.ParseError):
            self.send_error(404)
            return
        except (OSError, HTTPException):
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve(path, session, credential):
    if set(session) != {"secret", "games"} or not TOKEN.fullmatch(session["secret"]):
        raise ValueError("Invalid scraper session")
    with UnixStreamServer(str(path), Handler, bind_and_activate=False) as server:
        server.authorization = ("Bearer " + session["secret"]).encode()
        server.scraper = Scraper(credential, session["games"])
        server.server_bind()
        path.chmod(0o666)
        server.server_activate()
        try:
            server.serve_forever()
        finally:
            path.unlink(missing_ok=True)


def main():
    directory = Path(os.environ["CREDENTIALS_DIRECTORY"])
    # The supervisor provides a fresh session and a separate protected provider credential.
    session = (directory / "catalog.json").read_bytes()
    if len(session) > MAX_CATALOG:
        raise ValueError("Scraper catalogue exceeds the session limit")
    credential = provider_config((directory / "provider.json").read_bytes())
    import sys
    if sys.argv[1:] == ["editorial-lookup"]:
        print(json.dumps(editorial_lookup(credential, json.loads(session)), ensure_ascii=False))
        return
    if sys.argv[1:]:
        raise ValueError("Invalid scraper mode")
    serve(SOCKET, json.loads(session), credential)


if __name__ == "__main__":
    main()
