#!/usr/bin/env bash
# Repackage the exact R26 binaries with visual-only R26-FIX sources.
# No compiler, deployment, firmware changes, or service restarts.
set -euo pipefail
umask 022
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
L=$(realpath "${1:-$HOME/GitHub/emuelec-lab}")
THEME=$(realpath "${2:-$HOME/Downloads/EmuELEC-Themes/iconic-es.zip}")
C=$(realpath "${3:-$HOME/GitHub/vulkan-research/mali-panvk/vk05-probe/vk18/b8}")
cd "$R"
test -z "$(git status --porcelain)"
grep -q 'version="1.0.32"' addon/addon.xml
git log -1 --oneline

R26="$L/audit/r26-integrated.RgaeiCtN"
OLDNG="$L/audit/emuelec-1.0.31-c24079bb74a1-ng-z703spwi/script.emuelec.masqelec"
OLDNE="$L/audit/emuelec-1.0.31-c24079bb74a1-ne-2aqd_8jn/script.emuelec.masqelec"
P="$L/audit/r23-vulkan-fix2.chLeQGA6/driver/provider"
N="$L/build/r12-runtime-jplgNP"
E="$OLDNG/native-runtime/engines/galaxy.aarch64"
NL="$L/audit/r23-build.DJbBAMv3/native-galaxy-launch"
BASE="$L/audit/r24-usb-eacces-candidates.TTfUtIjv"
DUAL="$L/audit/r25-seccomp-final.76UrVkGw/ng-dual"
CSHA=4f8918ac7b6de42af7729aa3842a5599db21f71684a857a2b1f47d5d911ba4bf
LSHA=cb91f84cf2cd049b41e0c4952a86e466e36e031cb51d84fbccf3925dfd3f2713

echo "===== REGRESION COMPLETA ====="
PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests" \
    /usr/bin/python3 -m unittest discover -s tests

echo "===== R26 ORIGINAL / INTEGRIDAD ====="
printf '%s  %s\n' \
    4a5c3e4b35ce0bc662594550466e94f207783bcbc57c83ce7392fb81345b21d3 "$OLDNG/SHA256SUMS" \
    58a906a6c8c36c64463f50034f355c3393d134da11175a92cba6caef3ef40b7f "$OLDNE/SHA256SUMS" \
    "$CSHA" "$C/SHA256SUMS" "$LSHA" "$NL" | sha256sum -c -
(cd "$OLDNG"; sha256sum -c --quiet SHA256SUMS)
(cd "$OLDNE"; sha256sum -c --quiet SHA256SUMS)
(cd "$C"; sha256sum -c --quiet SHA256SUMS)
ESHA=$(awk '$2=="native-runtime/engines/galaxy.aarch64" {print $1}' "$OLDNG/SHA256SUMS")
NSHA=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["source_manifest_sha256"])' "$OLDNG/native-runtime/receipt.json")
printf '%s  %s\n' "$ESHA" "$E" "$NSHA" "$N/SHA256SUMS" | sha256sum -c -
(cd "$N"; sha256sum -c --quiet SHA256SUMS)
df -h "$L"

COMMON=(
    --lab-root "$L"
    --mame-build "$L/audit/mame-cores-yy0c_368"
    --platform-build "$L/audit/platform-cores-wbv2ob4o"
    --disc-build "$L/audit/disc-cores-dqkpssaj"
    --pce-build "$L/audit/pce-fast-tc_brynr"
    --iconic-theme "$THEME"
    --vulkan-provider "$P"
)
O=$(mktemp -d "$L/audit/r26-visual.XXXXXXXX")
echo "VISUAL_BUILD_LOGS=$O"
verify_reuse() {
    local old=$1 log=$2 out
    out=$(sed -n 's/^OUTPUT=//p' "$log")
    test -n "$out"
    /usr/bin/python3 - "$old" "$out/script.emuelec.masqelec" <<'PY'
import sys
from pathlib import Path
import package
old, new = map(Path, sys.argv[1:])
a, b = package.read_manifest(old), package.read_manifest(new)
# EmulationStation, all cores, all graphics and native runtimes, launch
# binaries and their receipts must remain byte-identical.
def engine(name):
    return name.startswith(("cores/", "lib/", "native-runtime/", "vulkan-runtime/")) or name in {
        "bin/emulationstation", "bin/retroarch", "runtime/seccomp-launch",
        "runtime/seccomp-arm64-canary", "runtime/retro-kodi-launch", "engines.json"}
before = {p: d for p, d in a.items() if engine(p)}
after = {p: d for p, d in b.items() if engine(p)}
if before != after:
    raise SystemExit("Unexpected R26 engine changes: " + ", ".join(sorted(
        p for p in before.keys() | after.keys() if before.get(p) != after.get(p))))
print(f"R26_BINARIES_REUSED=PASS FILES={len(before)} CORES={sum(p.startswith('cores/') and p.endswith('_libretro.so') for p in before)}")
PY
}

echo "===== EMPAQUETADO NG ====="
# PYTHONPATH is narrowly scoped to the comparison helper.
export PYTHONPATH="$R/tools:$R/addon:$R/addon/runtime"
/usr/bin/python3 tools/prepare-candidate.py ng "${COMMON[@]}" \
    --frontend-build "$R26/frontend/ng" \
    --runtime "$BASE/ng/script.emuelec.masqelec" \
    --retroarch-build "$R26/retroarch/ng-gles" --retroarch-vulkan-build "$R26/retroarch/ng-vulkan" \
    --vulkan-ng-ne-runtime "$BASE/ne/script.emuelec.masqelec" \
    --vulkan-ng-closure "$C" --vulkan-ng-closure-sha256 "$CSHA" \
    --ng-dual-launcher "$DUAL" \
    --native-runtime "$N" --native-runtime-manifest-sha256 "$NSHA" \
    --native-launcher "$NL" --native-launcher-sha256 "$LSHA" \
    --native-engine "$E" --native-engine-sha256 "$ESHA" | tee "$O/ng.log"
verify_reuse "$OLDNG" "$O/ng.log"

echo "===== EMPAQUETADO NE ====="
/usr/bin/python3 tools/prepare-candidate.py ne "${COMMON[@]}" \
    --frontend-build "$R26/frontend/ne" \
    --runtime "$BASE/ne/script.emuelec.masqelec" \
    --retroarch-build "$R26/retroarch/ne-gles" --retroarch-vulkan-build "$R26/retroarch/ne-vulkan" | tee "$O/ne.log"
verify_reuse "$OLDNE" "$O/ne.log"
echo "R26_1_0_32_CANDIDATES=PASS"
