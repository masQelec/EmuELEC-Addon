"""Private, explicitly requested ARM64 Vulkan experiment (not a GLES replacement)."""
import hashlib
import json
from pathlib import Path
import os
import re
import subprocess

PREFIX = "vulkan-runtime/"
RECEIPT = PREFIX + "receipt.json"
ICD = PREFIX + "icd.json"
ENGINE = PREFIX + "retroarch-vulkan"
NG_CORE = PREFIX + "cores/snes9x_libretro.so"
NG_EXTRA = PREFIX + "ng-lib/"
NG_SHARED = tuple("native-runtime/lib/" + name for name in (
    "ld-linux-aarch64.so.1", "libMali.so", "libSDL2-2.0.so.0",
    "libasound.so.2", "libc.so.6", "libdl.so.2", "libgcc_s.so.1",
    "libm.so.6", "libpthread.so.0", "librt.so.1", "libseccomp.so.2",
    "libstdc++.so.6", "libudev.so.1"))
NG_LOADER = NG_SHARED[0]
NG_MALI = NG_SHARED[1]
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
        expected.add(ENGINE)
        if platform == NG:
            if NG_CORE not in present:
                raise ValueError("Cross-ABI Vulkan engine refused: missing private SNES core")
            expected.add(NG_CORE)
            extra = {name for name in present if name.startswith(NG_EXTRA)}
            for name in extra:
                member = name.removeprefix(NG_EXTRA)
                if (not re.fullmatch(r"[A-Za-z0-9_+.-]+\.so(?:\.[A-Za-z0-9_.-]+)*", member)
                        or member in {Path(n).name for n in NG_SHARED}
                        or member in {"libEGL.so.1", "libGLESv2.so.2", "libvulkan.so.1", "libvulkan_panfrost.so"}):
                    raise ValueError("Invalid private Vulkan dependency")
            expected.update(extra)
    if present != expected or platform not in {NG, NE}:
        raise ValueError("Incomplete Vulkan runtime")
    receipt = json.loads(artifact(root, records, RECEIPT).read_bytes())
    private = platform == NG and ENGINE in present
    mode = ("private-ng-khr-display" if private else
            "experimental-khr-display" if ENGINE in present else "provider-only")
    if private and not set(NG_SHARED) <= records.keys():
        raise ValueError("Incomplete shared ARM64 runtime")
    if private:
        from native_runtime import PINNED
        if any(records.get(name) != digest for name, digest in PINNED.items()):
            raise ValueError("Unaccredited shared ARM64 provider")
    if receipt != {"schema": SCHEMA, "platform": platform, "abi": "aarch64",
                   "mode": mode, "commit": COMMIT,
                   "files": {name: records[name] for name in expected - {RECEIPT}},
                   **({"shared": {name: records[name] for name in NG_SHARED}} if private else {})}:
        raise ValueError("Invalid Vulkan runtime receipt")
    if json.loads(artifact(root, records, ICD).read_bytes()) != MANIFEST:
        raise ValueError("Invalid private ICD manifest")
    for name, digest in LIBRARIES.items():
        if records[name] != digest:
            raise ValueError("Unaccredited Vulkan library")
        artifact(root, records, name, (2, 183))
    if ENGINE in expected:
        binary = artifact(root, records, ENGINE, (2, 183))
        if private:
            artifact(root, records, NG_CORE, (2, 183))
            for name in sorted(set(NG_SHARED) | extra):
                artifact(root, records, name, (2, 183))
            if not os.access(root / NG_LOADER, os.X_OK):
                return False
        # If Kodi stripped the execute bit, keep the verified GLES route
        # usable and do not advertise or launch the experiment.
        return os.access(binary, os.X_OK)
    return False


def environment_for(environment, root=None, mali=None, *, private=False):
    """Do not leak caller-supplied Vulkan ICDs/layers or debug knobs into any game."""
    environment = {key: value for key, value in environment.items()
                   if not key.startswith(("VK_", "PANVK_", "KODIELEC_FBDEV_", "KBASE_", "KODIELEC_VULKAN_"))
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
        if private:
            # No ARM32 library directory, firmware GLES alias or caller-selected loader.
            environment.update({
                "LD_LIBRARY_PATH": private_library_path(root),
                "SDL_VIDEO_GL_DRIVER": str(mali),
                "SDL_VIDEO_EGL_DRIVER": str(mali),
                "SDL_VIDEODRIVER": "mali",
                "SDL_AUDIODRIVER": "alsa",
                "KBASE_LEGACY_STICKY": "1",
                "KODIELEC_VULKAN_STRICT_FAULTS": "1",
            })
    return environment


def private_library_path(root):
    return ":".join(str(root / name) for name in (PREFIX + "lib", NG_EXTRA.rstrip("/"), "native-runtime/lib"))



def private_dependency_check(root, records, environment):
    """Use the inherited ARM64 loader, without starting either game or engine."""
    allowed = {str(root / name) for name in (*NG_SHARED, *LIBRARIES, *(
        name for name in records if name.startswith(NG_EXTRA)))}
    command = [str(root / NG_LOADER), "--inhibit-cache", "--library-path",
               private_library_path(root), "--list"]
    for member in (ENGINE, NG_CORE):
        result = subprocess.run([*command, str(root / member)], env=environment,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, timeout=10, check=False)
        if result.returncode:
            raise ValueError("No se pudieron resolver las bibliotecas privadas ARM64")
        for line in result.stdout.splitlines():
            line = line.strip()
            if line.startswith("linux-vdso.so.1 "):
                continue
            path = line.split(" => ", 1)[-1].rsplit(" (", 1)[0].strip()
            if path not in allowed:
                raise ValueError("Dependencia ARM64 ajena al runtime privado: " + path)
    print("R24 NG_PRIVATE_DEPENDENCIES=PASS", flush=True)


def eligible(platform, system, engine):
    # The first physical exercise is software-rendered SNES, never a GPU core.
    return platform in {NG, NE} and system == "snes" and engine == "snes9x"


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
