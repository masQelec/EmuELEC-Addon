#!/usr/bin/env python3
"""Locate accredited inputs and prepare a development Kodi ZIP, without deployment."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import package

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent


def candidates(lab, filename):
    # The canonical build/audit areas contain the pinned objects and receipts.
    # Do not follow symlinks or recurse into unrelated firmware/source trees.
    for area in ("audit", "build"):
        root = lab / area
        if not root.is_dir():
            continue
        for directory, subdirs, files in os.walk(root, followlinks=False):
            subdirs[:] = sorted(d for d in subdirs
                               if d not in {".git", "__pycache__", "CMakeFiles"})
            if filename in files:
                yield Path(directory)


def runtime_candidate(lab, arch, explicit=None):
    locations = [explicit] if explicit is not None else candidates(lab, "SHA256SUMS")
    for path in locations:
        manifest = path / "SHA256SUMS"
        try:
            if manifest.is_symlink() or package.sha(manifest) != package.RUNTIME_MANIFEST[arch]:
                continue
            if (path / "r15-engines.json").is_file() and (path / "bin/retroarch").is_file():
                return path
        except OSError:
            continue
    raise FileNotFoundError(f"No {arch.upper()} runtime with the pinned manifest "
                            f"{package.RUNTIME_MANIFEST[arch]}")


def frontend_candidate(lab, arch, explicit=None):
    locations = [explicit] if explicit is not None else candidates(lab, "frontend-build.json")
    for path in locations:
        try:
            # Validates exact source, patch digests, ELF ABI and catalog markers.
            package.frontend_bytes(path, arch)
            return path
        except (OSError, ValueError, TypeError, KeyError):
            if explicit is not None:
                raise
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(package.RUNTIME_MANIFEST))
    parser.add_argument("--lab-root", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, help="override discovery with the exact pinned runtime")
    parser.add_argument("--frontend-build", type=Path, help="override discovery with an existing build receipt")
    parser.add_argument("--build-frontend", action="store_true", help="relink only if no matching receipt exists")
    parser.add_argument("--mame-build", type=Path, help="explicit non-commercial MAME lab build directory")
    parser.add_argument("--platform-build", type=Path, help="explicit platform lot for non-commercial lab use")
    parser.add_argument("--disc-build", type=Path, help="explicit disc core development overlay")
    parser.add_argument("--pce-build", type=Path, help="explicit verified Beetle PCE Fast build")
    parser.add_argument("--iconic-theme", type=Path, help="manually translated Iconic ES ZIP")
    parser.add_argument("--iconic-theme-sha256")
    parser.add_argument("--retroarch-build", type=Path, required=True)
    parser.add_argument("--vulkan-provider", type=Path)
    parser.add_argument("--retroarch-vulkan-build", type=Path)
    parser.add_argument("--vulkan-ng-ne-runtime", type=Path)
    parser.add_argument("--vulkan-ng-closure", type=Path)
    parser.add_argument("--vulkan-ng-closure-sha256")
    parser.add_argument("--ng-dual-launcher", type=Path)
    parser.add_argument("--native-runtime", type=Path)
    parser.add_argument("--native-runtime-manifest-sha256")
    parser.add_argument("--native-launcher", type=Path)
    parser.add_argument("--native-launcher-sha256")
    parser.add_argument("--native-engine", type=Path)
    parser.add_argument("--native-engine-sha256")
    args = parser.parse_args()
    if bool(args.iconic_theme) != bool(args.iconic_theme_sha256):
        parser.error("Final Iconic theme requires both ZIP and explicit SHA256")
    if args.iconic_theme:
        from iconic_theme_final import assets
        assets(args.iconic_theme, args.iconic_theme_sha256)
    if args.retroarch_vulkan_build and not args.vulkan_provider:
        parser.error("Experimental Vulkan engine requires an explicit provider")
    private = args.arch == "ng" and args.retroarch_vulkan_build is not None
    private_args = (args.vulkan_ng_ne_runtime, args.vulkan_ng_closure,
                    args.vulkan_ng_closure_sha256, args.ng_dual_launcher)
    if (private and not all(private_args)) or (not private and any(private_args)):
        parser.error("NG Vulkan requires the verified private closure and dual launcher")
    native_args = (args.native_runtime, args.native_runtime_manifest_sha256,
                   args.native_launcher, args.native_launcher_sha256)
    if any(native_args) and (not all(native_args) or args.arch != "ng"):
        parser.error("Native runtime requires all four inputs and NG")
    if (args.native_engine is None) != (args.native_engine_sha256 is None) or (args.native_engine and not all(native_args)):
        parser.error("Native engine requires a SHA256 and all four runtime inputs")
    if private and not all(native_args):
        parser.error("Private NG Vulkan requires the verified native runtime")
    lab = args.lab_root.resolve(strict=True)
    if not (lab / "audit").is_dir():
        parser.error("Existing laboratory audit directory required")
    # Never reset the user's tree or silently package modified tracked files.
    dirty = subprocess.check_output(["git", "-C", str(REPO), "status", "--porcelain",
                                     "--untracked-files=all"], text=True)
    if dirty:
        parser.error("Repository has local changes; preserve them and use a clean checkout for packaging")
    head = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
    runtime = runtime_candidate(lab, args.arch, args.runtime)
    # Verify the full tree once before any compilation or new artifact.
    records = package.read_manifest(runtime)
    package.verify_tree(runtime, records)
    frontend = frontend_candidate(lab, args.arch, args.frontend_build)
    if frontend is None and not args.build_frontend:
        parser.error("No compatible frontend receipt; retry with --build-frontend to relink the pinned inputs")
    version = ET.parse(REPO / "addon/addon.xml").getroot().attrib["version"]
    output = Path(tempfile.mkdtemp(prefix=f"emuelec-{version}-{head[:12]}-{args.arch}-",
                                  dir=lab / "audit"))
    print(f"SOURCE_HEAD={head}\nRUNTIME={runtime}\nOUTPUT={output}", flush=True)
    if frontend is None:
        subprocess.run([sys.executable, str(TOOLS / "build-emulationstation.py"), args.arch,
                        str(output / "frontend"), "--lab-root", str(lab)], check=True)
        frontend = output / "frontend" / args.arch
        print("FRONTEND_REUSED=NO", flush=True)
    else:
        print("FRONTEND_REUSED=YES", flush=True)
    print(f"FRONTEND={frontend}", flush=True)
    destination = output / "script.emuelec.masqelec"
    command = [sys.executable, str(TOOLS / "package.py"), args.arch, str(runtime),
               str(destination), "--frontend-build", str(frontend),
               "--es-source", str(lab / "build/r13-es"),
               "--retroarch-build", str(args.retroarch_build.resolve(strict=True))]
    if args.mame_build:
        command.extend(["--mame-build", str(args.mame_build.resolve(strict=True))])
    if args.platform_build:
        command.extend(["--platform-build", str(args.platform_build.resolve(strict=True))])
    if args.disc_build:
        command.extend(["--disc-build", str(args.disc_build.resolve(strict=True))])
    if args.pce_build:
        command.extend(["--pce-build", str(args.pce_build.resolve(strict=True))])
    if args.iconic_theme:
        command.extend(["--iconic-theme", str(args.iconic_theme.resolve(strict=True)),
                        "--iconic-theme-sha256", args.iconic_theme_sha256])
    for flag, path in (("--vulkan-provider", args.vulkan_provider),
                       ("--retroarch-vulkan-build", args.retroarch_vulkan_build),
                       ("--vulkan-ng-ne-runtime", args.vulkan_ng_ne_runtime),
                       ("--vulkan-ng-closure", args.vulkan_ng_closure),
                       ("--ng-dual-launcher", args.ng_dual_launcher)):
        if path:
            command.extend([flag, str(path.resolve(strict=True))])
    if args.vulkan_ng_closure_sha256:
        command.extend(["--vulkan-ng-closure-sha256", args.vulkan_ng_closure_sha256])
    if args.native_runtime:
        command.extend(["--native-runtime", str(args.native_runtime.resolve(strict=True)),
                        "--native-runtime-manifest-sha256", args.native_runtime_manifest_sha256,
                        "--native-launcher", str(args.native_launcher.resolve(strict=True)),
                        "--native-launcher-sha256", args.native_launcher_sha256])
    if args.native_engine:
        command.extend(["--native-engine", str(args.native_engine.absolute()),
                        "--native-engine-sha256", args.native_engine_sha256])
    subprocess.run(command, check=True)
    archives = list(output.glob("script.emuelec.masqelec-*.zip"))
    if len(archives) != 1:
        raise RuntimeError("Expected exactly one verified Kodi ZIP")
    archive = archives[0]
    if archive.name != f"script.emuelec.masqelec-{version}.zip":
        raise RuntimeError("Package version mismatch")
    receipt = {"source_head": head, "architecture": args.arch,
               "addon_version": version,
               "runtime_manifest": package.RUNTIME_MANIFEST[args.arch],
               "frontend_receipt": json.loads((frontend / "frontend-build.json").read_bytes()),
               "retroarch_receipt": json.loads((args.retroarch_build / "retroarch-build.json").read_bytes()),
               "iconic_theme_sha256": args.iconic_theme_sha256.lower() if args.iconic_theme else None,
               "package_sha256": package.sha(archive),
               "package_manifest": package.sha(destination / "SHA256SUMS"),
               "mame_lab_overlay": bool(args.mame_build),
               "platform_lab_overlay": bool(args.platform_build),
               "disc_lab_overlay": bool(args.disc_build),
               "pce_lab_overlay": bool(args.pce_build),
               "native_runtime_ng_overlay": bool(args.native_runtime),
               "native_engine_sha256": args.native_engine_sha256,
               "private_vulkan_provider": bool(args.vulkan_provider),
               "experimental_vulkan_engine": bool(args.retroarch_vulkan_build),
               "private_ng_vulkan": private,
               "ng_dual_launcher": bool(args.ng_dual_launcher)}
    (output / "candidate.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    print(f"ZIP={archive}\nBUILD_COMPLETE=1", flush=True)


if __name__ == "__main__":
    main()
