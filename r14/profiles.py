"""Role-specific environment for the existing R09 ES process."""
import json
import os
from pathlib import Path
import re
import stat
import sys

SHA = re.compile(r"[a-f0-9]{64}")


def directory(path, home):
    path = Path(path)
    if not path.is_absolute() or not path.is_relative_to(home) or path.resolve(strict=True) != path:
        raise ValueError("Profile path escapes the private R09 state")
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Insecure profile directory")
    return path


def private_file(path, home):
    path = Path(path)
    directory(path.parent, home)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size > 65536 or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise ValueError("Insecure profile configuration")
    return path


def launch(role_file, state, binary, arguments, inherited):
    """Build argv before exec. The R09 device/SDL/network settings remain inherited."""
    home = directory(state, Path(state))
    path = private_file(role_file, home)
    profile = json.loads(path.read_bytes())
    role = profile.get("role")
    env = {key: value for key, value in inherited.items()
           if not key.startswith("MASQELEC_C13_")}
    resources = Path(__file__).absolute().parents[1]
    command = [str(binary), *arguments]
    if role == "MASTER":
        if set(profile) != {"role", "editorial_config", "delta"}:
            raise ValueError("Invalid MASTER profile fields")
        delta = Path(profile["delta"])
        directory(delta.parent, home)
        if delta.exists() or delta.is_symlink():
            private_file(delta, home)
        env.update(MASQELEC_C13_ROLE="MASTER", MASQELEC_C13_EDITORIAL_DELTA=str(delta),
                   MASQELEC_C13_EDITORIAL_CONFIG=str(private_file(profile["editorial_config"], home)))
        command.insert(0, str(resources / "r13/launch-master.sh"))
    elif role == "CLIENT":
        if set(profile) != {"role", "views", "personal"}:
            raise ValueError("Invalid CLIENT profile fields")
        views = directory(profile["views"], home)
        personal = directory(profile["personal"], home)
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
