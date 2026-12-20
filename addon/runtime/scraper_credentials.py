"""Privileged credential storage; never imported by the isolated provider service."""
import os
from pathlib import Path
import stat
from profile_storage import atomic_write
from path_trust import TrustedTree
from scraper_service import CONFIG, provider_config

LEGACY = Path("/storage/.config/masqelec-retro-scraper/provider.json")

def read_private(path):
    with TrustedTree(path.parent, (path.name,)).open() as (fd, expected):
        if os.fstat(fd).st_mode & 0o077:
            raise PermissionError("Credential directory is not private")
        with os.fdopen(os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                              dir_fd=fd), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_nlink != 1:
                raise PermissionError("Credential file is not private")
            raw = stream.read(4097)
        if len(raw) > 4096:
            raise ValueError("Oversized credential")
        provider_config(raw)
        TrustedTree(path.parent, (path.name,)).verify(expected)
        return raw

def prepare_directory():
    with TrustedTree(CONFIG.parent.parent.parent, ()).open():
        CONFIG.parent.parent.mkdir(mode=0o755, exist_ok=True)
    with TrustedTree(CONFIG.parent.parent, ()).open():
        CONFIG.parent.mkdir(mode=0o700, exist_ok=True)
    with TrustedTree(CONFIG.parent, ()).open() as (fd, _):
        if os.fstat(fd).st_mode & 0o077:
            raise PermissionError("Credential directory is not private")

def load():
    # A present but invalid new configuration must never fall back to the old one.
    if os.path.lexists(CONFIG):
        return read_private(CONFIG)
    raw = read_private(LEGACY)
    prepare_directory()
    # Publish without replacing a concurrent configuration.
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(dir=CONFIG.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            try:
                os.link(temporary, CONFIG)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    from profile_storage import fsync_directory
    fsync_directory(CONFIG.parent)
    return read_private(CONFIG)

def save(raw):
    provider_config(raw)
    prepare_directory()
    atomic_write(CONFIG, raw)
