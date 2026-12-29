"""Read-only preflight on MASTER NG, with Kodi running and EmuELEC exited.

Run through SSH stdin. Never writes markers, starts downloads, restarts or mounts.
Counts candidate manifests only; individual signatures/closures are not validated here.
"""
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ADDONS = Path("/storage/.kodi/addons")
DATA = Path("/storage/.kodi/userdata/addon_data")
EMU = ADDONS / "script.emuelec.masqelec"
CLOUD_DATA = DATA / "service.cloud.masqelec" / "gaming-download-v1"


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
    for unit in ("kodi.service", "tvheadend.service", "masqelec-retro-supervisor.service",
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
