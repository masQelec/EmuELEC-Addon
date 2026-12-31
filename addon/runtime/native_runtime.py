"""Private ARM64 runtime for the opt-in NG native port pilot."""
import hashlib
import json
import os
from pathlib import Path
import stat

from native_registry import elf_abi
from path_trust import TrustedTree

BASE = "native-runtime"
RECEIPT = BASE + "/receipt.json"
LAUNCHER = "runtime/native-galaxy-launch"
ENGINE = BASE + "/engines/galaxy.aarch64"
ENGINE_LIMIT = 32 * 1024 * 1024
LIBRARIES = (
    "ld-linux-aarch64.so.1", "libMali.so", "libSDL2-2.0.so.0",
    "libasound.so.2", "libc.so.6", "libdl.so.2", "libgcc_s.so.1",
    "libm.so.6", "libpthread.so.0", "librt.so.1", "libseccomp.so.2",
    "libstdc++.so.6", "libudev.so.1",
)
ALIASES = ("libEGL.so.1", "libGLESv2.so.2")
LIB = BASE + "/lib/"
EXECUTABLES = (LAUNCHER, LIB + LIBRARIES[0], ENGINE)
PACKAGE_FILES = (LAUNCHER, *(LIB + name for name in LIBRARIES + ALIASES))
# Already audited R12 NG provider and private ARM64 loader.
PINNED = {
    LIB + "libMali.so": "fe6e0f3b8617657308f073ce2225a02fd9a260798c1d2fe319ff665a4d754470",
    LIB + "ld-linux-aarch64.so.1": "70d911127df6f37a249b1d841eeb2f8e6a078cab7ae4c22f4735327325e96808",
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def parse_manifest(raw):
    if len(raw) > 262144:
        raise ValueError("Oversized runtime manifest")
    result = {}
    for line in raw.decode("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if (len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)
                or not name or Path(name).as_posix() != name
                or name in result or Path(name).is_absolute() or ".." in Path(name).parts):
            raise ValueError("Invalid runtime manifest")
        result[name] = digest
    return result


def manifest(path):
    with path.open("rb") as stream:
        return parse_manifest(stream.read(262145))


def bundle(root, *, restore_modes=False):
    """Authenticate explicit private assets before use; no firmware dependency."""
    tree = TrustedTree(root, ("platform.txt", "SHA256SUMS", RECEIPT, *PACKAGE_FILES))
    expected = tree.verify()
    if (root / "platform.txt").read_text().strip() != "Amlogic-ng.arm":
        raise ValueError("Native ARM64 pilot is restricted to NG")
    checksums = manifest(root / "SHA256SUMS")
    with (root / RECEIPT).open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("Oversized native runtime receipt")
    receipt = json.loads(raw)
    if not isinstance(receipt, dict):
        raise ValueError("Invalid native runtime receipt")
    records = receipt.get("files")
    # An advertised engine is mandatory; never silently fall back if it is missing.
    has_engine = (ENGINE in checksums or os.path.lexists(root / ENGINE)
                  or isinstance(records, dict) and ENGINE in records)
    files = PACKAGE_FILES + ((ENGINE,) if has_engine else ())
    if has_engine:
        tree = TrustedTree(root, ("platform.txt", "SHA256SUMS", RECEIPT, *files))
        extended = tree.verify()
        if any(extended.get(path) != value for path, value in expected.items()):
            raise PermissionError("Native runtime changed during admission")
        expected = extended
    executables = tuple(name for name in EXECUTABLES if name in files)
    if (receipt.get("schema") != ("emuelec-native-runtime/2" if has_engine else "emuelec-native-runtime/1")
            or receipt.get("platform") != "ng"
            or not isinstance(records, dict) or set(records) != set(files)
            or sha(root / RECEIPT) != checksums.get(RECEIPT)):
        raise ValueError("Invalid native runtime receipt")
    if any(records.get(name) != digest for name, digest in PINNED.items()):
        raise ValueError("Native runtime provider does not match R12")
    for name in files:
        path = root / name
        if name == ENGINE and not 64 <= path.stat().st_size <= ENGINE_LIMIT:
            raise ValueError("Invalid packaged engine size")
        if records[name] != checksums.get(name) or sha(path) != records[name]:
            raise ValueError("Native runtime integrity mismatch: " + name)
        if name in tuple(LIB + alias for alias in ALIASES):
            if path.stat().st_size != 0:
                raise ValueError("Graphics alias must be an empty bind target")
        else:
            with path.open("rb") as stream:
                if elf_abi(stream.read(64)) != "aarch64":
                    raise ValueError("Native runtime ELF ABI mismatch")
    tree.verify(expected)
    if restore_modes:
        # Kodi may strip Unix execute bits. Only restore after the full
        # manifest and trust gate, and never permit writable/hardlinked files.
        for name in executables:
            fd = os.open(root / name, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                info = os.fstat(fd)
                if (info.st_ino != expected[root / name][1] or info.st_uid != 0
                        or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) not in {0o644, 0o755}):
                    raise PermissionError("Untrusted native executable mode")
                if not info.st_mode & stat.S_IXUSR:
                    os.fchmod(fd, 0o755)
                    os.fsync(fd)
            finally:
                os.close(fd)
        expected = tree.verify()
    if any(not os.access(root / name, os.X_OK) for name in executables):
        raise ValueError("Native launcher or interpreter is not executable")
    return tree, expected

def reuse_bundle(root, verified):
    """Reuse same-supervisor authentication only while the whole snapshot matches.

    Mode, inode, mount identity, size, mtime and ctime are rechecked. Never
    persist a cache on disk or accept a stale proof after a package change.
    """
    tree, expected = verified
    if tree.root != root:
        raise PermissionError("Verified native runtime belongs to another root")
    tree.verify(expected)
    return verified
