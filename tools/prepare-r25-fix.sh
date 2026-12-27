#!/usr/bin/env bash
# Reproduce the 1.0.30 candidates from the audited R25 inputs.
# No install, service restart, network transfer or firmware changes.
set -euo pipefail
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
L=$(realpath "${1:-$HOME/GitHub/emuelec-lab}")
THEME=$(realpath "${2:-$HOME/Downloads/EmuELEC-Themes/iconic-es.zip}")
C=$(realpath "${3:-$HOME/GitHub/vulkan-research/mali-panvk/vk05-probe/vk18/b8}")
cd "$R"
test -z "$(git status --porcelain)"
test "$(git ls-files -s addon/runtime/supervisor.py | cut -d' ' -f1)" = 100755
grep -q 'version="1.0.30"' addon/addon.xml
git log -1 --oneline

RA="$L/audit/r25-integrated.8sItBVXj"
P="$L/audit/r23-vulkan-fix2.chLeQGA6/driver/provider"
N="$L/build/r12-runtime-jplgNP"
E="$L/audit/r25-galaxy.xJhYk5Nj/galaxy-final.aarch64"
NL="$L/audit/r23-build.DJbBAMv3/native-galaxy-launch"
BASE="$L/audit/r24-usb-eacces-candidates.TTfUtIjv"
FRONT="$L/audit/r24-integrated.qOndDG7H/frontend"
SEC="$L/build/r09-a2c-ng/build-DOGnVp/stage/usr"
CSHA=4f8918ac7b6de42af7729aa3842a5599db21f71684a857a2b1f47d5d911ba4bf
ESHA=9292636c9e9a77dfc0e842bc4297d13cba062559e0efb042c69c858edaca65f8
LSHA=cb91f84cf2cd049b41e0c4952a86e466e36e031cb51d84fbccf3925dfd3f2713

echo "===== REGRESION COMPLETA ====="
PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests" \
    /usr/bin/python3 -m unittest discover -s tests
echo "===== INTEGRIDAD DE ENTRADAS ====="
printf '%s  %s\n' "$CSHA" "$C/SHA256SUMS" "$ESHA" "$E" "$LSHA" "$NL" | sha256sum -c -
(cd "$C"; sha256sum -c SHA256SUMS)
(cd "$N"; sha256sum -c SHA256SUMS)
NSHA=$(sha256sum "$N/SHA256SUMS" | cut -d' ' -f1)
df -h "$L"

echo "===== RECOMPILACION SECCOMP NG DUAL ====="
O=$(mktemp -d "$L/audit/r25-seccomp-final.XXXXXXXX")
bash "$R/tools/build-ng-dual-launcher.sh" "$L" "$O/ng-dual" "$SEC"
sha256sum "$O/ng-dual/seccomp-launch" "$O/ng-dual/seccomp-arm64-canary"

COMMON=(
    --lab-root "$L"
    --mame-build "$L/audit/mame-cores-yy0c_368"
    --platform-build "$L/audit/platform-cores-wbv2ob4o"
    --disc-build "$L/audit/disc-cores-dqkpssaj"
    --pce-build "$L/audit/pce-fast-tc_brynr"
    --iconic-theme "$THEME"
    --vulkan-provider "$P"
)
echo "===== EMPAQUETADO NG ====="
/usr/bin/python3 tools/prepare-candidate.py ng "${COMMON[@]}" \
    --frontend-build "$FRONT/ng" \
    --runtime "$BASE/ng/script.emuelec.masqelec" \
    --retroarch-build "$RA/ng-gles" --retroarch-vulkan-build "$RA/ng-vulkan" \
    --vulkan-ng-ne-runtime "$BASE/ne/script.emuelec.masqelec" \
    --vulkan-ng-closure "$C" --vulkan-ng-closure-sha256 "$CSHA" \
    --ng-dual-launcher "$O/ng-dual" \
    --native-runtime "$N" --native-runtime-manifest-sha256 "$NSHA" \
    --native-launcher "$NL" --native-launcher-sha256 "$LSHA" \
    --native-engine "$E" --native-engine-sha256 "$ESHA"

echo "===== EMPAQUETADO NE ====="
/usr/bin/python3 tools/prepare-candidate.py ne "${COMMON[@]}" \
    --frontend-build "$FRONT/ne" \
    --runtime "$BASE/ne/script.emuelec.masqelec" \
    --retroarch-build "$RA/ne-gles" --retroarch-vulkan-build "$RA/ne-vulkan"
echo "NG_DUAL_BUILD=$O/ng-dual"
echo "R25_1_0_30_CANDIDATES=PASS"
