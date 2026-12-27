"""Private, explicitly requested ARM64 Vulkan experiment (not a GLES replacement)."""
import hashlib
import json
from pathlib import Path
import os

PREFIX = "vulkan-runtime/"
RECEIPT = PREFIX + "receipt.json"
ICD = PREFIX + "icd.json"
ENGINE = PREFIX + "retroarch-vulkan"
LIBRARIES = {
    PREFIX + "lib/libvulkan.so.1": "b038053e0e8ff5986a9479e1c456440358325cc07b44b5873a62fe661ac8579b",
    PREFIX + "lib/libvulkan_panfrost.so": "eae1f626c5337f30ff5fe8732d9e12cbcbbf11884fa113f34f690171ca1f4a40",
}
COMMIT = "2f43c3a4bac4773242bd7ee6424bde26b2a1bfff"
# The pinned PanVK Meson ICD target advertises 1.4; actual device features
# and API version are queried by the Vulkan loader and engine.
MANIFEST = {"file_format_version": "1.0.0",
            "ICD": {"library_path": "./lib/libvulkan_panfrost.so", "api_version": "1.4.0"}}
NE = "Amlogic-ne.aarch64"
NG = "Amlogic-ng.arm"
SCHEMA = "emuelec-vulkan-runtime/1"


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def validate(root, records, platform, artifact):
    """Use the dispatcher's existing trusted asset verifier; no arbitrary paths."""
    present = {name for name in records if name.startswith(PREFIX)}
    if not present:
        if os.path.lexists(root / PREFIX.rstrip("/")):
            raise ValueError("Unregistered Vulkan runtime")
        return False
    expected = {RECEIPT, ICD, *LIBRARIES}
    if ENGINE in present:
        if platform != NE:
            raise ValueError("Cross-ABI Vulkan engine refused")
        expected.add(ENGINE)
    if present != expected or platform not in {NG, NE}:
        raise ValueError("Incomplete Vulkan runtime")
    receipt = json.loads(artifact(root, records, RECEIPT).read_bytes())
    mode = "experimental-khr-display" if ENGINE in present else "provider-only"
    if receipt != {"schema": SCHEMA, "platform": platform, "abi": "aarch64",
                   "mode": mode, "commit": COMMIT,
                   "files": {name: records[name] for name in expected - {RECEIPT}}}:
        raise ValueError("Invalid Vulkan runtime receipt")
    if json.loads(artifact(root, records, ICD).read_bytes()) != MANIFEST:
        raise ValueError("Invalid private ICD manifest")
    for name, digest in LIBRARIES.items():
        if records[name] != digest:
            raise ValueError("Unaccredited Vulkan library")
        artifact(root, records, name, (2, 183))
    if ENGINE in expected:
        binary = artifact(root, records, ENGINE, (2, 183))
        # If Kodi stripped the execute bit, keep the verified GLES route
        # usable and do not advertise or launch the experiment.
        return os.access(binary, os.X_OK)
    return False


def environment_for(environment, root=None, mali=None):
    """Do not leak caller-supplied Vulkan ICDs/layers or debug knobs into any game."""
    environment = {key: value for key, value in environment.items()
                   if not key.startswith(("VK_", "PANVK_", "KODIELEC_FBDEV_"))
                   and key not in {"LD_PRELOAD", "LD_AUDIT", "GLIBC_TUNABLES"}}
    if root is not None:
        if mali is None:
            raise ValueError("Missing qualified firmware EGL provider")
        environment.update({
            "LD_LIBRARY_PATH": f"{root / PREFIX / 'lib'}:{root / 'lib'}",
            "VK_DRIVER_FILES": str(root / ICD),
            "VK_ICD_FILENAMES": str(root / ICD),
            "VK_LOADER_LAYERS_DISABLE": "~implicit~",
            "KODIELEC_FBDEV_MALI_LIBRARY": str(mali),
        })
    return environment


def eligible(platform, system, engine):
    # The first physical exercise is software-rendered SNES, never a GPU core.
    return platform == NE and system == "snes" and engine == "snes9x"


def firmware_mali(elf):
    """Use only the firmware's named AArch64 Mali provider, not a game-supplied blob."""
    for name in ("libMali.so", "libGLESv2.so.2"):
        try:
            path = (Path("/usr/lib") / name).resolve(strict=True)
            if (not path.is_relative_to(Path("/usr/lib")) or not path.is_file()
                    or not path.name.startswith("libMali")):
                continue
            if path.stat().st_uid != 0 or path.stat().st_mode & 0o022:
                continue
            elf(path, (2, 183))
            return path
        except (OSError, ValueError):
            continue
    return None


def physical_display():
    # The validated WSI worker currently creates a fixed 1920x1080 EGL window.
    try:
        return Path("/sys/class/display/mode").read_text().strip() == "1080p60hz"
    except OSError:
        return False
