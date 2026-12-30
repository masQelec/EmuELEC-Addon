"""Transfer personal data through the supervisor without exposing USB writes to the engine."""

from contextlib import ExitStack, contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import stat
import struct
from tempfile import TemporaryFile
from threading import Event, Thread
from xml.etree import ElementTree as XML
from zipfile import ZipFile, BadZipFile

from path_trust import descriptor_mount
from storage import IDENTITY
from library import ART_FORMATS, GAMELIST_LIMIT, SUPPORTED, SYSTEM
from usb_collections import COLLECTION_LIMIT, collection_data

CREDENTIAL = "usb-persistence"
CREDS = Path("/run/credentials/masqelec-retro-frontend.service") / CREDENTIAL
MAX_BYTES = 128 * 1024 * 1024
ART_LIMIT = 8 * 1024 * 1024
GBA_LIMIT = 64 * 1024 * 1024
DIGEST = re.compile(r"[0-9a-f]{64}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
REGULAR = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def frame(stream, reply=None, *, limit=4096):
    if reply is not None:
        stream.write(json.dumps(reply).encode() + b"\n")
        stream.flush()
        return
    line = stream.readline(limit + 1)
    if len(line) > limit or not line.endswith(b"\n"):
        raise ValueError("Invalid USB persistence frame")
    return json.loads(line)


def transfer(source, destination, size):
    digest = hashlib.sha256()
    remaining = size
    while remaining:
        block = source.read(min(remaining, 256 * 1024))
        if not block:
            raise OSError("Truncated USB persistence transfer")
        digest.update(block)
        if destination is not None:
            destination.write(block)
        remaining -= len(block)
    return digest.hexdigest()


def gamelist_commands(root):
    return {XML.tostring(node) for node in root.iter()
            if node.tag.lower() in {"command", "launchcommand", "script"}}


def gamelist(data):
    text = data.decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper() or len(data) > GAMELIST_LIMIT:
        raise ValueError("Invalid USB gamelist")
    try:
        root = XML.fromstring(text)
    except XML.ParseError as error:
        raise ValueError("Invalid USB gamelist") from error
    if root.tag != "gameList":
        raise ValueError("Invalid USB gamelist")
    return root


def art_header(signature, extension):
    if extension == ".png":
        return signature.startswith(b"\x89PNG\r\n\x1a\n")
    if extension == ".webp":
        return signature[:4] == b"RIFF" and signature[8:12] == b"WEBP"
    return signature.startswith(b"\xff\xd8\xff")


def open_dir(parent, component, mount, *, create=False):
    if create:
        try:
            os.mkdir(component, 0o755, dir_fd=parent)
            os.fsync(parent)
        except FileExistsError:
            pass
    child = os.open(component, DIRECTORY, dir_fd=parent)
    if descriptor_mount(child) != mount:
        os.close(child)
        raise ValueError("USB persistence crossed a mount")
    return child


@contextmanager
def volume_path(path, mount, parts, *, create=False, reading=False):
    """Pin each path component by descriptor and refuse links and nested mounts."""
    with ExitStack() as stack:
        current = os.open("/", DIRECTORY)
        stack.callback(os.close, current)
        for part in path.parts[1:]:
            current = os.open(part, DIRECTORY, dir_fd=current)
            stack.callback(os.close, current)
        if descriptor_mount(current) != mount or (not reading and os.fstatvfs(current).f_flag & os.ST_RDONLY):
            raise ValueError("El montaje del USB propietario cambió o no permite la operación")
        for part in parts:
            current = open_dir(current, part, mount, create=create)
            stack.callback(os.close, current)
        yield current


@contextmanager
def snapshot(directory, mount, name):
    try:
        fd = os.open(name, REGULAR, dir_fd=directory)
    except FileNotFoundError:
        yield None, 0, None
        return
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (descriptor_mount(fd) != mount or not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1 or info.st_size > MAX_BYTES):
            raise ValueError("Invalid USB snapshot")
        digest = transfer(stream, None, info.st_size)
        stream.seek(0)
        yield stream, info.st_size, digest


class Broker:
    """Serve portable data and selected GBA files from the admitted USB mounts."""

    def __init__(self, path, sources, *, games=(), download_pilot=None, refresh_library=None):
        self.path = path
        self.download_pilot = download_pilot
        self.secret = secrets.token_hex(32)
        self.refresh_library = refresh_library
        self.replace_library(sources, games)
        self.done = Event()

    def replace_library(self, sources, games):
        games = tuple(games)
        volumes, roms, mounts = {}, {}, {}
        for source in sources:
            if source.volume is None:
                continue
            fd = os.open(source.roms, DIRECTORY)
            try:
                mount = descriptor_mount(fd)
                if source.mount_id and source.mount_id != mount:
                    raise ValueError("El montaje USB cambió antes de preparar la sesión")
                with volume_path(source.volume, mount, (), reading=source.readonly):
                    mounts[source.identity] = (source, mount)
                    if not source.readonly:
                        volumes[source.identity] = (source, mount)
            finally:
                os.close(fd)
        for game in games:
            if game.source not in mounts or game.system != "gba" or game.path.suffix.lower() != ".gba":
                continue
            source, mount = mounts[game.source]
            try:
                info = game.path.lstat()
            except FileNotFoundError:
                continue
            if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= GBA_LIMIT):
                token = hashlib.sha256(game.key.encode()).hexdigest()
                relative = game.path.relative_to(source.system_directory("gba"))
                if relative.parts and ".." not in relative.parts:
                    parents = game.path.parent.relative_to(source.volume).parts
                    roms[game.source, token] = (source.volume, mount, parents, relative.name, info)
        self.volumes, self.roms = volumes, roms
        self.games = {hashlib.sha256(game.key.encode()).hexdigest(): game
                      for game in games if game.source in volumes}

    def writable(self):
        return {identity: str(source.volume) for identity, (source, _) in self.volumes.items()}

    def __enter__(self):
        self.listener = socket.socket(socket.AF_UNIX)
        try:
            self.listener.bind(str(self.path))
            self.path.chmod(0o666)
            self.listener.listen(2)
            self.listener.settimeout(0.25)
            self.worker = Thread(target=self.serve, daemon=True)
            self.worker.start()
        except BaseException:
            self.listener.close()
            raise
        return {"socket": str(self.path), "secret": self.secret,
                "writable": self.writable(),
                **({"download_pilot": True} if self.download_pilot is not None else {})}

    def __exit__(self, *exc):
        self.done.set()
        self.listener.close()
        self.path.unlink(missing_ok=True)
        # A pilot request may hold the trusted download owner. Join it
        # before closing the owner or releasing the session journal.
        self.worker.join(timeout=None if self.download_pilot is not None else 1)

    def serve(self):
        while not self.done.is_set():
            try:
                connection, _ = self.listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            try:
                with connection:
                    connection.settimeout(5)
                    with connection.makefile("rwb") as stream:
                        try:
                            pid, _, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                            self.request(stream, peer_pid=pid)
                        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
                            frame(stream, {"error": str(error)})
            except OSError:
                continue

    def request(self, stream, *, peer_pid=None):
        request = frame(stream)
        if not isinstance(request, dict) or not hmac.compare_digest(str(request.get("secret", "")), self.secret):
            raise ValueError("USB persistence authentication failed")
        if isinstance(request.get("op"), str) and request["op"].startswith("r29-"):
            if self.download_pilot is None or peer_pid is None:
                raise PermissionError("Download pilot unavailable")
            if request["op"] == "r29-route-confirm":
                if set(request) != {"op", "secret", "remote", "local"}:
                    raise ValueError("Invalid live route request")
                return frame(stream, {"ok": self.download_pilot.confirm_route(
                    peer_pid, request["remote"], request["local"], self.games, self.volumes)})
            if request["op"] == "r29-save-aliases":
                if set(request) != {"op", "secret", "token"}:
                    raise ValueError("Invalid save alias request")
                return frame(stream, {"pairs": self.download_pilot.save_aliases(
                    peer_pid, request["token"], self.games, self.volumes)})
            if request["op"] in {"r29-library", "r29-library-status"}:
                if set(request) != {"op", "secret"}:
                    raise ValueError("Invalid USB library request")
                refresh = request["op"] == "r29-library"
                with self.download_pilot.lock:
                    self.download_pilot.library_peer(peer_pid, refresh=refresh)
                    jobs = self.download_pilot.owner.queue.snapshot()
                    download_snapshot = self.download_pilot.owner.snapshot()
                    if refresh:
                        if self.refresh_library is None:
                            raise PermissionError("USB library refresh unavailable")
                        self.replace_library(*self.refresh_library())
                        self.catalog_aliases = self.download_pilot.catalog_aliases(self.games, self.volumes, jobs)
                    from download_status import completion_generation
                    reply = {"writable": self.writable(),
                             "completion": completion_generation(download_snapshot),
                             "aliases": getattr(self, "catalog_aliases", []),
                             "external_state_required": self.download_pilot.external_state_required(jobs)}
                    if len(json.dumps(reply).encode()) >= 32768:
                        raise ValueError("USB library exceeds credential limit")
                    return frame(stream, reply)
            return frame(stream,self.download_pilot.request(peer_pid,request))
        operation, identity, system, token = (request[key] for key in ("op", "source", "system", "token"))
        if (operation not in {"load", "save", "gamelist", "art", "collections", "gba"} or not IDENTITY.fullmatch(identity)
                or not SYSTEM.fullmatch(system) or not DIGEST.fullmatch(token)):
            raise ValueError("Invalid USB persistence key")
        if operation == "gba":
            if system != "gba" or (identity, token) not in self.roms:
                raise ValueError("ROM GBA fuera del catálogo USB admitido")
            return self.read_rom(stream, self.roms[identity, token])
        source, mount = self.volumes[identity]
        volume = source.volume
        parents = ("emulators", "personal", "emuelec-v1", identity, system)
        name = token + ".zip"
        mode, limit = 0o600, MAX_BYTES
        if operation == "collections":
            parents = parents[:-1]
            name, mode, limit = "collections.json", 0o644, COLLECTION_LIMIT
        if operation in {"gamelist", "art"}:
            if system not in SUPPORTED:
                raise ValueError("Invalid USB gamelist platform")
            parents = source.system_directory(system).relative_to(volume).parts
            name, mode, limit = "gamelist.xml", 0o644, GAMELIST_LIMIT
        if operation == "art":
            extension = request["extension"]
            if extension not in ART_FORMATS:
                raise ValueError("Invalid USB artwork extension")
            parents += ("images",)
            name, limit = token + extension, ART_LIMIT
        if operation == "load":
            with ExitStack() as stack:
                try:
                    directory = stack.enter_context(volume_path(volume, mount, parents))
                except FileNotFoundError:
                    frame(stream, {"size": 0, "sha256": None})
                    return
                with snapshot(directory, mount, name) as (source, size, digest):
                    frame(stream, {"size": size, "sha256": digest})
                    if size:
                        transfer(source, stream, size)
                        stream.flush()
            return
        size, expected = request["size"], request["previous"]
        if type(size) is not int or not 0 < size <= limit or (
                expected is not None and not DIGEST.fullmatch(expected)):
            raise ValueError("Invalid USB save size or revision")
        with volume_path(volume, mount, parents, create=operation in {"save", "art", "collections"}) as directory:
            with snapshot(directory, mount, name) as (original, _, actual):
                if actual != expected and not (operation == "art" and actual == token):
                    raise ValueError("La partida USB cambió desde su lectura")
                allowed_commands = (gamelist_commands(gamelist(original.read(GAMELIST_LIMIT + 1)))
                                    if operation == "gamelist" and original else set())
            temporary = ".pending-" + secrets.token_hex(16)
            fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_RDWR, mode, dir_fd=directory)
            try:
                with os.fdopen(fd, "w+b") as target:
                    os.fchmod(fd, mode)
                    digest = transfer(stream, target, size)
                    if operation in {"art", "gamelist", "collections"}:
                        target.seek(0)
                    if operation == "art" and (digest != token or not art_header(target.read(12), extension)):
                        raise ValueError("Invalid USB artwork")
                    if operation == "gamelist" and gamelist_commands(gamelist(target.read(size))) - allowed_commands:
                        raise ValueError("El gamelist USB contiene comandos nuevos")
                    if operation == "collections":
                        collection_data(target.read(size))
                    target.flush()
                    os.fsync(target.fileno())
                if self.done.is_set():
                    raise OSError("USB session closed")
                with volume_path(volume, mount, parents) as visible:
                    if not os.path.samestat(os.fstat(visible), os.fstat(directory)):
                        raise ValueError("USB persistence directory changed")
                with snapshot(directory, mount, name) as (_, _, actual):
                    if actual != expected and not (operation == "art" and actual == token):
                        raise ValueError("La partida USB cambió durante la escritura")
                if digest != actual:
                    os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
                    os.fsync(directory)
            finally:
                try:
                    os.unlink(temporary, dir_fd=directory)
                except FileNotFoundError:
                    pass
        frame(stream, {"sha256": digest})

    @staticmethod
    def read_rom(stream, selection):
        volume, mount, parents, name, original = selection
        with volume_path(volume, mount, parents, reading=True) as directory:
            fd = os.open(name, REGULAR, dir_fd=directory)
            with os.fdopen(fd, "rb") as source:
                current = os.fstat(fd)
                if (descriptor_mount(fd) != mount or not os.path.samestat(current, original)
                        or (current.st_mode, current.st_size, current.st_nlink, current.st_ctime_ns)
                        != (original.st_mode, original.st_size, original.st_nlink, original.st_ctime_ns)):
                    raise ValueError("La ROM USB cambió desde su admisión")
                frame(stream, {"size": current.st_size})
                digest = transfer(source, stream, current.st_size)
                stream.flush()
                current = os.fstat(fd)
                if (current.st_mtime_ns, current.st_ctime_ns) != (original.st_mtime_ns, original.st_ctime_ns):
                    raise ValueError("La ROM USB cambió durante la lectura")
                frame(stream, {"sha256": digest})


def archive_path(name):
    parts = name.split("/")
    return (len(parts) <= 16 and all(part not in {"", ".", ".."} and len(part) <= 255
                                    and not any(ord(c) < 32 or c in '\\:' for c in part)
                                    for part in parts))


def restore_archive(stream, workspace, *, roots=None):
    with ZipFile(stream) as archive:
        members = archive.infolist()
        if (len(members) > 4096 or sum(item.file_size for item in members) > MAX_BYTES
                or len({item.filename for item in members}) != len(members)
                or any(not archive_path(item.filename) or (roots is not None and
                        ("/" not in item.filename or item.filename.split("/", 1)[0] not in roots))
                       for item in members)):
            raise ValueError("El archivo personal USB no es válido")
        for item in members:
            path = workspace / item.filename
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as target, archive.open(item) as source:
                shutil.copyfileobj(source, target)


def descriptor_mount_for_path(path):
    fd = os.open(path, DIRECTORY)
    try:
        return descriptor_mount(fd)
    finally:
        os.close(fd)


def create_archive(stream, workspace, *, roots=None):
    with ZipFile(stream, "w") as archive:
        root_device = workspace.stat().st_dev
        if roots is not None:
            if any(path.name not in roots for path in workspace.iterdir()):
                raise ValueError("Unexpected native personal path")
            root_mount = descriptor_mount_for_path(workspace)
        size = count = 0
        def fail_walk(error):
            raise error
        for parent, directories, files in os.walk(workspace, onerror=fail_walk if roots is not None else None):
            directories.sort()
            if Path(parent) == workspace:
                directories[:] = [name for name in directories if (name in roots if roots is not None
                                      else name not in {"bios", "cache", "shadercache"})]
            if roots is not None:
                if Path(parent) == workspace and files:
                    raise ValueError("Unexpected root native personal file")
                for name in directories:
                    directory = Path(parent) / name
                    if (not stat.S_ISDIR(directory.lstat().st_mode) or
                            descriptor_mount_for_path(directory) != root_mount):
                        raise ValueError("Unsafe native personal directory")
            for name in sorted(files):
                path = Path(parent) / name
                relative = path.relative_to(workspace).as_posix()
                fd = os.open(path, REGULAR)
                with os.fdopen(fd, "rb") as source:
                    info = os.fstat(fd)
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                            or info.st_dev != root_device or not archive_path(relative)
                            or (roots is not None and descriptor_mount(fd) != root_mount)):
                        raise ValueError("Invalid personal file")
                    size += info.st_size
                    count += 1
                    if size > MAX_BYTES or count > 4096:
                        raise ValueError("Los datos personales USB exceden el límite")
                    with archive.open(relative, "w") as target:
                        transfer(source, target, info.st_size)
    if stream.tell() > MAX_BYTES:
        raise ValueError("Los datos personales USB exceden el límite")


class Personal:
    def __init__(self, credential, source, system, token):
        self.credential = credential
        self.key = {"secret": credential["secret"], "source": source, "system": system, "token": token}
        self.previous = None

    @contextmanager
    def connect(self, operation, **options):
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(25)
            connection.connect(self.credential["socket"])
            with connection.makefile("rwb") as stream:
                frame(stream, {**self.key, "op": operation, **options})
                yield stream

    @staticmethod
    def response(stream):
        result = frame(stream)
        if "error" in result:
            raise ValueError(result["error"])
        return result

    def load(self, workspace, *, roots=None):
        with self.connect("load") as stream:
            reply = self.response(stream)
            self.previous = reply["sha256"]
            if reply["size"]:
                with TemporaryFile(dir=workspace.parent) as data:
                    if transfer(stream, data, reply["size"]) != self.previous:
                        raise ValueError("USB snapshot digest mismatch")
                    restore_archive(data, workspace, roots=roots)

    def load_sram(self, workspace):
        """Read only save RAM and engine provenance from a secondary archive."""
        from download_personal import SRAM_NAMES, MAX_SRAM, ENGINE_RECEIPT
        limits = {name: MAX_SRAM for name in SRAM_NAMES}
        limits[ENGINE_RECEIPT] = 4096
        with self.connect("load") as stream:
            reply = self.response(stream)
            size = reply["size"]
            if type(size) is not int or not 0 <= size <= MAX_BYTES:
                raise ValueError("Invalid secondary USB snapshot size")
            if not size:
                return
            with TemporaryFile(dir=workspace) as raw:
                if transfer(stream, raw, size) != reply["sha256"]:
                    raise ValueError("Secondary USB snapshot digest mismatch")
                try:
                    with ZipFile(raw) as archive:
                        members = archive.infolist()
                        if (len(members) > 4096 or len({m.filename for m in members}) != len(members)
                                or sum(m.file_size for m in members) > MAX_BYTES
                                or any(not archive_path(m.filename) for m in members)):
                            raise ValueError("Invalid secondary USB archive")
                        for member in members:
                            if member.filename not in limits:
                                continue
                            if not 0 < member.file_size <= limits[member.filename]:
                                raise ValueError("Invalid secondary SRAM size")
                            with archive.open(member) as source:
                                data = source.read(limits[member.filename] + 1)
                            if len(data) != member.file_size:
                                raise ValueError("Incomplete secondary SRAM")
                            fd = os.open(workspace / member.filename,
                                         os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                            with os.fdopen(fd, "wb") as target:
                                target.write(data)
                except BadZipFile as error:
                    raise ValueError("Invalid secondary USB archive") from error

    def load_gba(self, target):
        with self.connect("gba") as stream:
            size = self.response(stream)["size"]
            if type(size) is not int or not 0 < size <= GBA_LIMIT:
                raise ValueError("Tamaño de ROM GBA inválido")
            with target.open("xb") as content:
                digest = transfer(stream, content, size)
                if self.response(stream)["sha256"] != digest:
                    raise ValueError("La ROM GBA transferida no coincide")

    def save(self, workspace, *, roots=None):
        with TemporaryFile(dir=workspace.parent) as data:
            create_archive(data, workspace, roots=roots)
            size = data.tell()
            data.seek(0)
            with self.connect("save", size=size, previous=self.previous) as stream:
                digest = transfer(data, stream, size)
                stream.flush()
                if self.response(stream)["sha256"] != digest:
                    raise ValueError("USB save digest mismatch")

    def gamelist(self, data, previous):
        self.send_blob("gamelist", data, previous)

    def send_blob(self, operation, data, previous):
        with self.connect(operation, size=len(data), previous=previous) as stream:
            stream.write(data)
            stream.flush()
            if self.response(stream)["sha256"] != hashlib.sha256(data).hexdigest():
                raise ValueError("USB metadata digest mismatch")

    def art(self, asset):
        size = asset.stat().st_size
        if not 0 < size <= ART_LIMIT:
            raise ValueError("La imagen USB excede el límite")
        with os.fdopen(os.open(asset, REGULAR), "rb") as file:
            digest = transfer(file, None, size)
            file.seek(0)
            extension = asset.suffix.lower()
            with self.connect("art", size=size, previous=None, extension=extension, token=digest) as stream:
                transfer(file, stream, size)
                stream.flush()
                if self.response(stream)["sha256"] != digest:
                    raise ValueError("USB art digest mismatch")
        return "./images/" + digest + extension
