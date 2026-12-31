"""Project native custom collections into a USB session and commit stable members."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat

from editorial import durable_replace
from path_trust import read_mounts
from library import file_under
from profiles import mount_at, directory

COLLECTION_LIMIT = 1024 * 1024
STABLE_KEY = re.compile(r"[a-f0-9]{64}")


def valid_name(name):
    return (0 < len(name) <= 100 and name == name.strip() and name not in {".", ".."}
            and all(ord(char) >= 32 and char not in '\\/:*?"<>|~' for char in name))


def collection_data(raw):
    if len(raw) > COLLECTION_LIMIT:
        raise ValueError("Colecciones USB demasiado grandes")
    obj = json.loads(raw)
    if not isinstance(obj, dict) or obj.get("schema") != 1 or set(obj) != {"schema", "collections"}:
        raise ValueError("Formato de colecciones USB inválido")
    rows = obj["collections"]
    if not isinstance(rows, dict) or len(rows) > 256:
        raise ValueError("Colecciones USB inválidas")
    for name, members in rows.items():
        if (not valid_name(name) or not isinstance(members, list)
                or not all(isinstance(item, str) and STABLE_KEY.fullmatch(item) for item in members)
                or len(members) != len(set(members))):
            raise ValueError("Miembros de colección USB inválidos")
    return rows


def load(source):
    if source.volume is None:
        return {}, None
    store = source.volume / "emulators/personal/emuelec-v1" / source.identity / "collections.json"
    try:
        path = file_under(source.volume, store)
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {}, None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Archivo de colecciones USB inválido")
        raw = stream.read(COLLECTION_LIMIT + 1)
    return collection_data(raw), hashlib.sha256(raw).hexdigest()


def native_directory(home):
    path = home / ".emulationstation/collections"
    mount, = [item for item in read_mounts() if item.mount_id == mount_at(path)]
    if mount.target != path or mount.fs != "tmpfs" or mount.readonly:
        raise ValueError("Falta el espacio de colecciones aislado de EmulationStation")
    return path


def catalog_paths(entries, runtime, key_for, *, catalog_root=None):
    from native_library import personal_entry
    return {key_for(entry): ("cloud" if personal_entry(entry) else entry.source,
                             (catalog_root or runtime / "catalog") / entry.system / (key_for(entry) + ".game"))
            for entry in entries if entry.source.startswith("usb-") or personal_entry(entry)}


def cloud_store(home):
    parent = home / "collections"
    parent.mkdir(mode=0o700, exist_ok=True)
    directory(parent, home)
    return parent / "cloud.json"


def load_cloud(home):
    path = cloud_store(home)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1
                or mount_at(path) != mount_at(home)):
            raise ValueError("Invalid private Cloud collections")
        return collection_data(stream.read(COLLECTION_LIMIT + 1))


def project(entries, sources, runtime, native, key_for, *, home=None, catalog_root=None):
    visible = catalog_paths(entries, runtime, key_for, catalog_root=catalog_root)
    merged = {}
    baseline = {}
    for source in sources:
        collections, digest = load(source)
        baseline[source.identity] = {"collections": collections, "digest": digest}
        for name, members in collections.items():
            resolved = [str(visible[key][1]) for key in members
                        if key in visible and visible[key][0] == source.identity]
            merged.setdefault(name, []).extend(resolved)
    if home is not None and any(identity == "cloud" for identity, _ in visible.values()):
        try:
            collections = load_cloud(home)
        except (OSError, ValueError):
            print("EmuELEC: colecciones Cloud no disponibles; conservadas sin modificar", flush=True)
        else:
            baseline["cloud"] = {"collections": collections, "digest": None}
            for name, members in collections.items():
                merged.setdefault(name, []).extend(str(visible[key][1]) for key in members
                    if key in visible and visible[key][0] == "cloud")
    from persistent_library import put
    for file in native.glob("custom-*.cfg"):
        if file.name[7:-4] not in merged:
            file.unlink()
    for name, members in merged.items():
        put(native / ("custom-" + name + ".cfg"), "".join(row + "\n" for row in members).encode())
    put(runtime / "usb-collections.json", json.dumps({
        "volumes": baseline, "visible": {key: identity for key, (identity, _) in visible.items()},
    }).encode())


def native_members(native, paths):
    resolved = {}
    files = sorted(native.glob("custom-*.cfg"))
    if len(files) > 256:
        raise ValueError("Demasiadas colecciones de EmulationStation")
    for file in files:
        name = file.name[7:-4]
        if not valid_name(name):
            continue
        fd = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Colección nativa inválida")
            raw = stream.read(COLLECTION_LIMIT + 1)
        if len(raw) > COLLECTION_LIMIT:
            raise ValueError("Colección nativa demasiado grande")
        resolved[name] = {paths[line]: None for line in raw.decode().splitlines() if line in paths}
    return resolved


def persist(entries, sources, runtime, native, credential, key_for, *, home=None, catalog_root=None):
    from usb_persistence import Personal

    baseline = json.loads((runtime / "usb-collections.json").read_bytes())
    paths = {str(path): key for key, (identity, path) in catalog_paths(entries, runtime, key_for, catalog_root=catalog_root).items()
             if baseline["visible"].get(key) == identity}
    current = native_members(native, paths)
    present = set(paths.values())
    if home is not None and "cloud" in baseline["volumes"]:
        try:
            old = baseline["volumes"]["cloud"]["collections"]
            if load_cloud(home) != old:
                raise ValueError("Cloud collections changed during session")
            result = {}
            for name in sorted(set(old) | set(current)):
                missing = [key for key in old.get(name, []) if key not in present]
                selected = [key for key in current.get(name, {}) if baseline["visible"].get(key) == "cloud"]
                if missing or selected:
                    result[name] = missing + selected
            if result != old:
                raw = json.dumps({"schema": 1, "collections": result}, ensure_ascii=False).encode()
                collection_data(raw)
                durable_replace(cloud_store(home), raw)
        except (OSError, ValueError):
            print("EmuELEC: no se actualizaron las colecciones Cloud", flush=True)
    for source in sources:
        identity = source.identity
        if source.readonly or identity not in baseline["volumes"]:
            continue
        original = baseline["volumes"][identity]
        result = {}
        old = original["collections"]
        for name in sorted(set(old) | set(current)):
            missing = [key for key in old.get(name, []) if key not in present]
            selected = [key for key in current.get(name, {}) if baseline["visible"].get(key) == identity]
            if missing or selected:
                result[name] = missing + selected
        if result == old:
            continue
        raw = json.dumps({"schema": 1, "collections": result}, ensure_ascii=False).encode()
        collection_data(raw)
        Personal(credential, identity, "collections", "0" * 64).send_blob("collections", raw, original["digest"])
