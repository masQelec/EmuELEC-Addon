"""Read-only preflight on MASTER NG, with Kodi running and EmuELEC exited.

Run through SSH stdin. Never writes markers, starts downloads, restarts or mounts.
Counts candidate manifests only; individual signatures/closures are not validated here.
"""
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ADDONS = Path("/storage/.kodi/addons")
DATA = Path("/storage/.kodi/userdata/addon_data")
EMU = ADDONS / "script.emuelec.masqelec"
CLOUD = ADDONS / "service.cloud.masqelec"
CLOUD_PROFILE = DATA / "service.cloud.masqelec"
CLOUD_DATA = CLOUD_PROFILE / "gaming-download-v1"
# Exact Git blob identities from 60506b5a65f77398626e064c70a1f155e97d8b9e.
# Diagnostic fingerprint only, not a substitute for signed release validation.
FIX1 = {
    "gaming_download_runtime": "e2fe0d82398ae3c2e8f9e2cd9e1e19260458a96b",
    "gaming_download_navigation": "548f5b32c9069d9ef796ceb2889fa408c9246dab",
    "gaming_download_manifest": "3f90f446bbda4d03339a0a88bd61e532e0188bee",
    "gaming_download_producer": "91cc4cf3d523bb6eba7b6b87b2db8bb8c9018f8c",
    "gaming_download_transport": "a561a194da6eeb6ae2d3a9e6c2c14b7a2b9cc8af",
    "gaming_download": "6b5252f5fb95dd851d1c3e63445141aeaa0e9818",
    "gaming_ipc": "b87c3966ef110d5477bf2500d9c57603017655f5",
    "cloud_daemon": "8a620ea1d3199848e33df1fea5c9d83ec00e0b48",
    "quiesce": "83f4f76ad945f583aa3cdf7b60458bbab3686c8c",
}


def installed_blob(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                    or info.st_mode & 0o022 or not 0 < info.st_size <= 4 * 1024 * 1024):
                return "UNSAFE"
            raw = stream.read(info.st_size + 1)
            after = os.fstat(stream.fileno())
            current = path.lstat()
            def identity(item):
                return (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
            if len(raw) != info.st_size or not identity(info) == identity(after) == identity(current):
                return "CHANGED"
            return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    except FileNotFoundError:
        return "ABSENT"
    except OSError:
        return "UNREADABLE"


def installed_fix1():
    matches = 0
    for name, expected in FIX1.items():
        current = installed_blob(CLOUD / "lib" / (name + ".py"))
        state = "MATCH" if current == expected else "DIFFERENT" if len(current) == 40 else current
        print("CLOUD_FIX1_" + name + "=" + state)
        matches += state == "MATCH"
    print("CLOUD_FIX1_CODE=" + ("PASS" if matches == len(FIX1) else "NOT_EXACT"))
    return matches == len(FIX1)



def marker(path, expected):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                    or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
                return "INVALID"
            return "ARMED" if stream.read(len(expected) + 1) == expected else "INVALID"
    except FileNotFoundError:
        return "ABSENT"
    except OSError:
        return "INVALID"


def candidate_manifests(path):
    try:
        if path.is_symlink() or not path.is_dir():
            return 0
        return sum(1 for entry in path.iterdir()
                   if re.fullmatch(r"gc-[0-9a-f]{32}\.json", entry.name)
                   and stat.S_ISREG(entry.lstat().st_mode))
    except OSError:
        return 0


def main():
    if os.geteuid() != 0:
        print("PREFLIGHT=ROOT_REQUIRED")
        return 2
    from xml.etree import ElementTree
    for name in ("script.emuelec.masqelec", "service.cloud.masqelec"):
        try:
            print(name + "_VERSION=" + ElementTree.parse(ADDONS / name / "addon.xml").getroot().get("version", "?"))
        except (OSError, ElementTree.ParseError):
            print(name + "_VERSION=UNAVAILABLE")
    installed_fix1()
    for unit in ("kodi.service", "tvheadend.service", "masqelec-cloud-backend.service", "masqelec-retro-supervisor.service",
                 "masqelec-retro-frontend.service", "masqelec-retro-game.service"):
        result = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5)
        print(unit + "=" + result.stdout.strip())
    print("CLOUD_MARKER=" + marker(CLOUD_DATA / "pilot-enable", b"R30-C-MASTER\n"))
    print("EMUELEC_MARKER=" + marker(DATA / "script.emuelec.masqelec/runtime/r29-master-pilot", b"R29-MASTER-PILOT/1\n"))
    print("LOCAL_MANIFEST_CANDIDATES=" + str(candidate_manifests(CLOUD_DATA / "manifests")))
    sys.path.insert(0, str(EMU / "runtime"))
    gateway = None
    try:
        from gaming_ipc import Gateway, DOWNLOAD, DOWNLOAD_NAV_OPS, DOWNLOAD_NAVIGATION
        gateway = Gateway()
        print("CLOUD_ROLE=" + gateway.role())
        print("CLOUD_IPC_VERSION=" + gateway.control.capabilities["cloud_version"])
        advertised = gateway.control.capabilities["protocols"].get(DOWNLOAD, [])
        print("DOWNLOAD_PROTOCOL=" + ("YES" if gateway.control.supports(DOWNLOAD) else "NO"))
        print("NAVIGATION_ADMISSION=" + ("YES" if DOWNLOAD_NAV_OPS <= set(advertised) else "NO"))
        if gateway.control.supports(DOWNLOAD):
            caps = gateway.download("capabilities")
            print("DOWNLOAD_CAPABILITY_RESULT=" + str(caps.get("result", "UNKNOWN")))
            print("DOWNLOAD_PRODUCTION=" + str(caps.get("production", "UNKNOWN")))
            print("NAVIGATION_EXTENSION=" + ("YES" if DOWNLOAD_NAVIGATION in caps.get("extensions", []) else "NO"))
        from download_protocol import pinned_key
        pinned_key()
        print("MANIFEST_KEY=PASS")
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        print("CLOUD_PREFLIGHT_ERROR=" + type(error).__name__)
        return 1
    finally:
        if gateway is not None:
            gateway.close()
    print("PREFLIGHT=COMPLETE_READ_ONLY")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
