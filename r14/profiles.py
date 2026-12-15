"""Role-specific environment for the existing R09 ES process."""
import json
import os
from pathlib import Path
import re
import stat
import sys

from r13.path_trust import LOCAL_FILESYSTEMS, check_node, descriptor_mount, read_mounts

SHA = re.compile(r"[a-f0-9]{64}")
STATE_ALIAS = Path("/var/lib/masqelec_retro")
PRIVATE_STATE = Path("/var/lib/private/masqelec_retro")
STORAGE = Path("/storage")


def mount_at(path):
    fd = os.open(path, os.O_PATH | os.O_NOFOLLOW)
    try:
        return descriptor_mount(fd)
    finally:
        os.close(fd)


def state_directory(path):
    """Resolve the single StateDirectory alias provided by the R09 unit."""
    path = Path(path)
    if path not in {STATE_ALIAS, PRIVATE_STATE}:
        return directory(path, path)
    mounts = read_mounts()
    root = Path("/")
    root_mount, = [mount for mount in mounts if mount.mount_id == mount_at(root)]
    for parent in PRIVATE_STATE.parents:
        info = parent.lstat()
        check_node(parent, info, root_mount, directory=True,
                   readonly=parent == root and bool(os.statvfs(parent).f_flag & os.ST_RDONLY))
    link = STATE_ALIAS.lstat()
    if (not stat.S_ISLNK(link.st_mode) or link.st_uid != 0
            or os.readlink(STATE_ALIAS) not in {"private/masqelec_retro", str(PRIVATE_STATE)}
            or STATE_ALIAS.resolve(strict=True) != PRIVATE_STATE):
        raise ValueError("Unexpected DynamicUser StateDirectory alias")
    home = directory(PRIVATE_STATE, PRIVATE_STATE)
    home_rows = [mount for mount in mounts if mount.target == home]
    storage_id = mount_at(STORAGE)
    storage, = [mount for mount in mounts if mount.mount_id == storage_id]
    if len(home_rows) != 1:
        raise ValueError("Missing or stacked DynamicUser state mount")
    target, = home_rows
    expected_root = Path(storage.root) / ".masqelec-retro/data"
    current_link = STATE_ALIAS.lstat()
    if (storage.target != STORAGE or target.mount_id != mount_at(home)
            or target.device != storage.device or target.fs != storage.fs
            or target.fs not in LOCAL_FILESYSTEMS or Path(target.root) != expected_root
            or target.readonly or target.super_readonly
            or os.statvfs(home).f_flag & os.ST_RDONLY
            or not home.samefile(STATE_ALIAS)
            or not os.path.samestat(current_link, link) or current_link.st_ctime_ns != link.st_ctime_ns):
        raise ValueError("Unexpected DynamicUser state mount")
    return home


def state_path(path, home):
    path = Path(path)
    if home == PRIVATE_STATE and path.is_relative_to(STATE_ALIAS):
        return home / path.relative_to(STATE_ALIAS)
    return path


def directory(path, home):
    path = Path(path)
    home = Path(home)
    if not path.is_absolute() or not path.is_relative_to(home) or path.resolve(strict=True) != path:
        raise ValueError("Profile path escapes the private R09 state")
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Insecure profile directory")
    if path != home:
        expected = mount_at(home)
        current = home
        for component in path.relative_to(home).parts:
            current /= component
            if mount_at(current) != expected:
                raise ValueError("Profile crossed the private R09 state mount")
    return path


def private_file(path, home):
    path = Path(path)
    directory(path.parent, home)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size > 65536 or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise ValueError("Insecure profile configuration")
    if mount_at(path) != mount_at(home):
        raise ValueError("Profile crossed the private R09 state mount")
    return path


def read_profile(path, home):
    path = private_file(path, home)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (info != path.lstat() or not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or descriptor_mount(fd) != mount_at(home)):
            raise ValueError("Profile changed while opening")
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Oversized profile configuration")
    return json.loads(raw)


def launch(role_file, state, binary, arguments, inherited):
    """Build argv before exec. The R09 device/SDL/network settings remain inherited."""
    home = state_directory(state)
    profile = read_profile(state_path(role_file, home), home)
    role = profile.get("role")
    env = {key: value for key, value in inherited.items()
           if not key.startswith("MASQELEC_C13_")}
    resources = Path(__file__).absolute().parents[1]
    command = [str(binary), *arguments]
    if role == "MASTER":
        if set(profile) != {"role", "editorial_config", "delta"}:
            raise ValueError("Invalid MASTER profile fields")
        delta = state_path(profile["delta"], home)
        directory(delta.parent, home)
        if delta.exists() or delta.is_symlink():
            private_file(delta, home)
        env.update(MASQELEC_C13_ROLE="MASTER", MASQELEC_C13_EDITORIAL_DELTA=str(delta),
                   MASQELEC_C13_EDITORIAL_CONFIG=str(private_file(state_path(profile["editorial_config"], home), home)))
        command.insert(0, str(resources / "r13/launch-master.sh"))
    elif role == "CLIENT":
        if set(profile) != {"role", "views", "personal"}:
            raise ValueError("Invalid CLIENT profile fields")
        views = directory(state_path(profile["views"], home), home)
        personal = directory(state_path(profile["personal"], home), home)
        if personal.is_relative_to(views) or views.is_relative_to(personal):
            raise ValueError("Personal state and catalogue must be separate")
        alias = views / "current"
        if alias.is_symlink():
            generation = os.readlink(alias)
            if not SHA.fullmatch(generation):
                raise ValueError("Invalid immutable local view alias")
            directory(views / generation, home)
        elif alias.exists():
            raise ValueError("Unexpected local view entry")
        env.update(MASQELEC_C13_CLIENT_VIEW=str(alias), MASQELEC_C13_PERSONAL=str(personal))
    else:
        raise ValueError("Unknown R09 catalog profile")
    return command, env


def main():
    binary, *arguments = sys.argv[1:]
    command, env = launch(os.environ["MASQELEC_R14_PROFILE"], os.environ["MASQELEC_DATA"],
                          binary, arguments, os.environ)
    os.execve(command[0], command, env)


if __name__ == "__main__":
    main()
