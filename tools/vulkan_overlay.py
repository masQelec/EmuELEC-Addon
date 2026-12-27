"""Package an explicit Vulkan build without replacing the base RetroArch or GLES."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from vulkan_runtime import (PREFIX, RECEIPT, ICD, ENGINE, LIBRARIES, COMMIT,
                            MANIFEST, NE, NG, SCHEMA, encoded, hash_bytes, NG_SHARED)
from vulkan_provider import verified_build_provider
from retroarch_overlay import receipt, needed, digest

MENU_PATCH = Path(__file__).resolve().parent / "src/retroarch-vulkan-menu.patch"


def engine_receipt(directory, provider, *, private=False):
    info, data = receipt(directory, "ne", filename="retroarch-vulkan")
    if (b"MASQELEC_VULKAN_MENU_V1" not in data or b"khr_display" not in data
            or b"vulkan" not in data or int.from_bytes(data[16:18], "little") not in {2, 3}):
        raise ValueError("Missing Vulkan context or independent menu")
    if private:
        from ng_vulkan_overlay import arm64
        arm64(directory / "retroarch-vulkan", executable=True)
    return {**info, "mode": "private-ng-khr-display" if private else "experimental-khr-display",
            "vulkan_menu_patch_sha256": digest(MENU_PATCH.read_bytes()),
            "provider": provider}, data


def verified_files(provider_path, engine_path, arch, reference, *, native=None,
                   ne_runtime=None, extra_runtime=None, extra_sha=None):
    if arch not in {"ng", "ne"}:
        raise ValueError("Invalid Vulkan architecture")
    private = arch == "ng" and engine_path is not None
    if private and not all((native, ne_runtime, extra_runtime, extra_sha)):
        raise ValueError("NG requires a private runtime, pinned NE core and verified dependency closure")
    if not private and any((ne_runtime, extra_runtime, extra_sha)):
        raise ValueError("Private NG inputs require an NG Vulkan engine")
    provider = verified_build_provider(provider_path)
    output = {}
    for target, expected in LIBRARIES.items():
        name = Path(target).name
        if provider["files"][name]["sha256"] != expected:
            raise ValueError("Provider differs from the clean VK32 candidate: " + name)
        data = (provider_path / name).read_bytes()
        if hash_bytes(data) != expected:
            raise ValueError("Provider changed during admission")
        output[target] = data
    output[ICD] = encoded(MANIFEST)
    if engine_path is not None:
        info, data = engine_receipt(engine_path, provider, private=private)
        recorded = engine_path / "vulkan-engine-build.json"
        if recorded.is_symlink() or json.loads(recorded.read_bytes()) != info:
            raise ValueError("Vulkan engine receipt mismatch")
        if not private and needed(engine_path / "retroarch-vulkan") - needed(reference) - {"libvulkan.so.1"}:
            raise ValueError("Unaccredited experimental engine dependency")
        output[ENGINE] = data
        if private:
            from ng_vulkan_overlay import extra_closure
            output.update(extra_closure(engine_path, provider_path, ne_runtime,
                                        extra_runtime, extra_sha, native))
    output[RECEIPT] = encoded({
        "schema": SCHEMA, "platform": NE if arch == "ne" else NG, "abi": "aarch64",
        "mode": "private-ng-khr-display" if private else ("experimental-khr-display" if ENGINE in output else "provider-only"),
        **({"shared": {name: hash_bytes(native[name]) for name in NG_SHARED}} if private else {}),
        "commit": COMMIT, "files": {name: hash_bytes(data) for name, data in output.items()},
    })
    return output
