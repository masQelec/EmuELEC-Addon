# SPDX-License-Identifier: GPL-2.0-or-later
"""Pinned Ed25519 navigation authority shared by authenticated Cloud manifests."""
import hashlib
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory

KEY = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/gaming-navigation-v1/navigation-public.pem")
KEY_SHA256 = "4c1566b8a16ffe5c29ae258b90fd45da579ef313340b726194529d8546f7d504"


def require(ok, message="Invalid Cloud signature"):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned_key():
    # The file belongs to Cloud, but its SHA-256 is compiled into our client.
    # No key accepted from a manifest, IPC reply, or frontend.
    fd = os.open(KEY, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1
                and 0 < info.st_size <= 4096, "Untrusted navigation key")
        raw = stream.read(4097)
    require(sha(raw) == KEY_SHA256, "Navigation key pin mismatch")
    return raw


def _verify(message, signature, key):
    require(type(key) is bytes and 0 < len(key) <= 4096)
    with TemporaryDirectory(prefix="masqelec-cloud-verify-") as dirname:
        folder = Path(dirname)
        public, body, sig = (folder / name for name in ("public", "body", "sig"))
        public.write_bytes(key)
        body.write_bytes(message)
        sig.write_bytes(signature)
        def run(*args):
            try:
                result = subprocess.run(["/usr/bin/openssl", *args], stdin=subprocess.DEVNULL,
                                        capture_output=True, timeout=10)
            except (OSError, subprocess.SubprocessError) as error:
                raise ValueError("Manifest signature verifier unavailable") from error
            require(result.returncode == 0, "Manifest signature rejected")
            return result.stdout
        der = run("pkey", "-pubin", "-in", str(public), "-outform", "DER")
        require(len(der) == 44 and der.startswith(bytes.fromhex("302a300506032b6570032100")),
                "Expected Ed25519 navigation key")
        run("pkeyutl", "-verify", "-pubin", "-inkey", str(public), "-rawin",
            "-in", str(body), "-sigfile", str(sig))
