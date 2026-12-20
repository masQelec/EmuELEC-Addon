"""Path-free editorial exchange; never performs ROM IO or provider requests."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from datetime import date
from tempfile import TemporaryDirectory

from gaming_v1 import unique_object, uuid_text
from gaming_mixed import canonical
from profile_storage import atomic_write, fsync_directory
from scraper_service import verify_image

PROTOCOL = "c13-editorial/2"
HEX = re.compile(r"[a-f0-9]{64}")
GAME = re.compile(r"gc-[a-f0-9]{32}")
LIMIT = 8 * 1024**2
MEDIA_LIMIT = 64 * 1024**2  # conservative producer batch budget; not a wire limit
ROWS_LIMIT = 85000
STATES = {"APPLIED", "UNCHANGED", "STALE", "INVALID"}
ROLES = {"cover", "logo", "screenshot"}
TEXT = {"title": 256, "description": 4096, "genre": 256, "developer": 256,
        "publisher": 256, "region": 256, "language": 256}
TYPES = {"image/png", "image/jpeg", "image/webp"}
INBOX = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/gaming-runtime-v1/inbox")


def hex_digest(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def game_id(value):
    return isinstance(value, str) and GAME.fullmatch(value) is not None


def capability(raw):
    if len(raw) > 4096:
        raise ValueError("Oversized editorial capability")
    obj = json.loads(raw, object_pairs_hook=unique_object)
    if (not isinstance(obj, dict) or set(obj) != {"version", "result", "role", "editorial_protocols"}
            or obj["version"] != "gaming-navigation/1" or obj["result"] != "OK"
            or obj["role"] not in ("MASTER", "CLIENT")
            or not isinstance(obj["editorial_protocols"], list)
            or not all(isinstance(item, str) for item in obj["editorial_protocols"])):
        raise ValueError("Invalid editorial capability")
    return obj["role"] == "MASTER" and PROTOCOL in obj["editorial_protocols"]


def require_master(command):
    if not capability(command("editorial-capabilities")):
        raise PermissionError("C13 v2 not authorized")


def validate_metadata(fields):
    if not isinstance(fields, dict) or set(fields) - (set(TEXT) | {"release_date", "players", "rating"}):
        raise ValueError("Invalid editorial fields")
    for key, value in fields.items():
        if key in TEXT:
            if (not isinstance(value, str) or not value.strip() or len(value) > TEXT[key]
                    or any(ord(char) < 32 and char not in "\t\r\n" for char in value)):
                raise ValueError("Invalid editorial text")
        elif key == "release_date":
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError("Invalid editorial date")
            date.fromisoformat(value)
        elif key == "players":
            if type(value) is int and value > 0:
                continue
            # Emit only a conservative subset of documented player ranges.
            match = re.fullmatch(r"([1-9][0-9]{0,2})-([1-9][0-9]{0,2})", value) if isinstance(value, str) else None
            if not match or int(match[1]) > int(match[2]):
                raise ValueError("Invalid player count")
        elif type(value) not in (int, float) or not 0 <= value <= 1:
            raise ValueError("Invalid rating")


def validate_batch(obj):
    if (not isinstance(obj, dict) or set(obj) != {"schema", "library", "inventory_generation", "games"}
            or type(obj["schema"]) is not int or obj["schema"] != 2 or not uuid_text(obj["library"])
            or not hex_digest(obj["inventory_generation"]) or not isinstance(obj["games"], dict)
            or not 0 < len(obj["games"]) <= ROWS_LIMIT):
        raise ValueError("Invalid C13 v2 batch")
    images = {}
    for key, row in obj["games"].items():
        if (not game_id(key) or not isinstance(row, dict)
                or set(row) != {"resource_revision", "metadata", "images"}
                or not hex_digest(row["resource_revision"]) or not isinstance(row["images"], dict)
                or row["images"].keys() - ROLES or not (row["metadata"] or row["images"])):
            raise ValueError("Invalid C13 v2 row")
        validate_metadata(row["metadata"])
        for descriptor in row["images"].values():
            if (not isinstance(descriptor, dict) or set(descriptor) != {"bytes", "sha256", "type"}
                    or not hex_digest(descriptor["sha256"]) or not isinstance(descriptor["type"], str)
                    or descriptor["type"] not in TYPES
                    or type(descriptor["bytes"]) is not int or not 0 < descriptor["bytes"] <= LIMIT):
                raise ValueError("Invalid C13 image descriptor")
            digest = descriptor["sha256"]
            if digest in images and images[digest] != descriptor:
                raise ValueError("Conflicting C13 image descriptor")
            images[digest] = descriptor
    raw = canonical(obj)
    if len(raw) > LIMIT or sum(d["bytes"] for d in images.values()) > MEDIA_LIMIT:
        raise ValueError("C13 batch exceeds producer limit")
    return raw, images


def check_media(descriptors, media):
    if set(descriptors) != set(media):
        raise ValueError("C13 media set differs from descriptors")
    for digest, descriptor in descriptors.items():
        data = media[digest]
        if (not isinstance(data, bytes) or len(data) != descriptor["bytes"]
                or hashlib.sha256(data).hexdigest() != digest
                or not verify_image(descriptor["type"], data)):
            raise ValueError("Invalid C13 media content")


def read_file(path, limit=LIMIT):
    from path_trust import descriptor_mount
    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        expected = descriptor_mount(parent)
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o022 or info.st_nlink != 1
                or descriptor_mount(stream.fileno()) != expected):
            raise PermissionError("Untrusted C13 file")
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("Invalid C13 file size")
    return raw


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique_object)


def marker(path):
    try:
        value = decode(read_file(path, 4096))
    except FileNotFoundError:
        return None
    if (not isinstance(value, dict) or set(value) != {"schema", "sha256"}
            or type(value["schema"]) is not int or value["schema"] != 2
            or not hex_digest(value["sha256"])):
        raise ValueError("Invalid C13 ready marker")
    return value["sha256"]


def validate_ack(raw, sha, batch):
    obj = decode(raw)
    if (not isinstance(obj, dict) or set(obj) != {"schema", "sha256", "library", "generation", "games"}
            or type(obj["schema"]) is not int or obj["schema"] != 2 or obj["sha256"] != sha
            or obj["library"] != batch["library"] or not hex_digest(obj["generation"])
            or not isinstance(obj["games"], dict) or set(obj["games"]) != set(batch["games"])
            or not all(isinstance(state, str) and state in STATES for state in obj["games"].values())):
        raise ValueError("C13 ACK does not match pending batch")
    return obj


def safe_dir(path, boundary, create=False):
    """Descendants of the already trusted inbox; no links or nested mounts."""
    from path_trust import descriptor_mount
    fd = os.open(boundary, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        expected = descriptor_mount(fd)
        for part in path.relative_to(boundary).parts:
            if part in ("", ".", ".."):
                raise ValueError("Invalid C13 path")
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if info.st_uid != os.geteuid() or info.st_mode & 0o022 or descriptor_mount(fd) != expected:
                raise PermissionError("Untrusted C13 directory")
    finally:
        os.close(fd)


def media_path(root, digest):
    return root / "gaming" / "media" / "sha256" / digest[:2] / digest


def existing_generation(inbox, sha):
    root = inbox / "generations" / sha
    safe_dir(root, inbox)
    raw = read_file(root / "editorial.json")
    batch = decode(raw)
    expected, descriptors = validate_batch(batch)
    if expected != raw or hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError("C13 generation changed")
    for digest, descriptor in descriptors.items():
        path = media_path(root, digest)
        safe_dir(path.parent, inbox)
        check_media({digest: descriptor}, {digest: read_file(path)})
    return batch


def publish(inbox, batch, media):
    """Internal transport. Caller must hold the session lock and authorize rights."""
    raw, descriptors = validate_batch(batch)
    check_media(descriptors, media)
    sha = hashlib.sha256(raw).hexdigest()
    ready = inbox / "ready-v2.json"
    receipt = inbox / "ack-v2.json"
    pending = marker(ready)
    if pending is not None:
        previous = existing_generation(inbox, pending)
        if pending == sha:
            return sha  # idempotent retry: unchanged marker and no provider repeat
        validate_ack(read_file(receipt), pending, previous)
        if previous["library"] != batch["library"]:
            raise ValueError("C13 ACK belongs to a different library")
    elif os.path.lexists(receipt):
        raise ValueError("Orphan C13 ACK requires reconciliation")
    generations = inbox / "generations"
    safe_dir(generations, inbox, create=True)
    target = generations / sha
    if os.path.lexists(target):
        existing_generation(inbox, sha)
    else:
        with TemporaryDirectory(prefix=".c13-v2-", dir=generations) as temporary:
            stage = Path(temporary)
            atomic_write(stage / "editorial.json", raw)
            for digest, data in media.items():
                path = media_path(stage, digest)
                safe_dir(path.parent, inbox, create=True)
                atomic_write(path, data)
            for directory, _, _ in os.walk(stage, topdown=False):
                fsync_directory(Path(directory))
            # The producer lock serializes writers; never overwrite a generation.
            stage.rename(target)
            fsync_directory(generations)
    if pending is not None:
        # Only retire our exact acknowledged delivery. Keep its immutable generation.
        # Drop ready first: a crash can leave an orphan ACK, never a new ready
        # paired with an old ACK. An orphan is blocked for operator reconciliation.
        if marker(ready) != pending:
            raise ValueError("C13 marker changed before retirement")
        validate_ack(read_file(receipt), pending, previous)
        ready.unlink()
        fsync_directory(inbox)
        receipt.unlink()
        fsync_directory(inbox)
    atomic_write(ready, canonical({"schema": 2, "sha256": sha}))
    return sha


def export_authorized(batch, media, *, rights_confirmed=False):
    """Privileged entrypoint for an authorized manual editorial export, not a provider."""
    from gaming_v1 import installed_command
    from cloud_navigation import Navigation
    from profile_storage import CONTROL, control_lock, idle
    from path_trust import TrustedTree
    import subprocess
    if rights_confirmed is not True:
        raise PermissionError("Editorial redistribution rights not confirmed")
    root = Path("/storage/.kodi/addons/service.cloud.masqelec")
    def call(*args, **kwargs):
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=10, **kwargs)
    with control_lock(CONTROL):
        idle(call)
        command = installed_command(root, navigation=True)
        require_master(command)
        view = Navigation(command, decode(command("view")))
        validate_batch(batch)
        if (batch["library"] != view.library or batch["inventory_generation"] != view.generation
                or any(view.games.get(key, {}).get("resource_revision") != row["resource_revision"]
                       for key, row in batch["games"].items())):
            raise ValueError("Editorial result must match current public inventory")
        require_master(command)
        with TrustedTree(INBOX, ()).open():
            return publish(INBOX, batch, media)
