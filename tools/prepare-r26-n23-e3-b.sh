#!/bin/bash
# Manual source candidate only. No installation, cloud marker or publication.
set -euo pipefail
R=$(cd -- "$(/usr/bin/dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$R"
source tools/sdk/env.sh
sdk_host_env
test -z "$(git status --porcelain)"
if [[ -n "${NATIVE_LAUNCHER_REUSE:-}" ]]; then
    echo "SQUASHFS_R01 requires a rebuilt auxiliary launcher; unset NATIVE_LAUNCHER_REUSE" >&2
    exit 1
fi

if [[ -z "${CC:-}" && -z "${R18_SECCOMP_PREFIX:-}" && -z "${NATIVE_PRIVATE_LIB:-}" ]]; then
    sdk_env ng-native
fi
: "${CC:?absolute accredited AArch64 GCC path}"
: "${R18_SECCOMP_PREFIX:?accredited ARM64 static libseccomp prefix}"
: "${NATIVE_PRIVATE_LIB:?accredited private AArch64 glibc usr/lib64}"
bash tools/sdk/validate-native.sh --selected
sdk_require_packaging
G="${GITHUB_ROOT:-$HOME/GitHub}"
ES="${ES_SOURCE:-$G/emuelec-lab/build/r13-es}"
FRONT="${FRONTEND_BUILD:?R34 frontend build parent with current patch receipts}"
THEME="${ICONIC_THEME:-$HOME/Downloads/EmuELEC-Themes/iconic-es.zip}"
NG="${NG_BASE:-$G/emuelec-artifacts/r28-fix-1.0.36-20261228-190608/ng/script.emuelec.masqelec-1.0.36.zip}"
# NE base is intentionally explicit: do not select an arbitrary ZIP.
OUT="${OUT:-$G/emuelec-artifacts/r26-n23-e3-b-$(date +%Y%m%d-%H%M%S)}"
if [[ -e "$OUT" ]]; then
    echo "Output already exists: $OUT (use a new OUT separate from FRONTEND_BUILD)" >&2
    exit 1
fi
for target in ng ${NE_BASE:+ne}; do
    for input in emulationstation frontend-build.json; do
        if [[ ! -s "$FRONT/$target/$input" ]]; then
            echo "Missing frontend build input: $FRONT/$target/$input" >&2
            exit 1
        fi
    done
done
mkdir -p "$OUT"
export PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests"
export PYTHONDONTWRITEBYTECODE=1
git rev-parse HEAD | tee "$OUT/source-commit.txt"
sdk_host_python | tee "$OUT/host-python.txt"
sdk_run_host "$HOST_PYTHON" -m unittest discover -s tests > "$OUT/regression.log" 2>&1 || {
    tail -n 40 "$OUT/regression.log"; exit 1;
}
tail -n 5 "$OUT/regression.log"
printf '%s  %s\n' \
 f2ef98d6670490338bb69c952be3accddd816392379001b091fa10f84399babc "$NG" \
 1981933f1233fee71a9e3e3bbbf164f5455ef6f9742e2d0e34953126cb97eebb "$THEME" | sha256sum -c -
# Independently verify the fixed engine against the historical ZIP before
# launcher reuse/build and repackage. No file is extracted by this probe.
sdk_run_host "$HOST_PYTHON" tools/audit-native-engine.py 1.0.36 "$NG" | tee "$OUT/native-engine-provenance.log"
# R01 changes only the auxiliary launcher, not the Galaxy engine.
# The historical FIX1 launcher cannot validate immutable SquashFS data.
bash tools/build-native-launcher.sh "$OUT/native-galaxy-launch" | tee "$OUT/native-launcher-build.log"
LSHA=$(sha256sum "$OUT/native-galaxy-launch" | cut -d' ' -f1)
sdk_run_host "$HOST_PYTHON" tools/repackage-r29.py ng "$NG" "$OUT/ng" --frontend-build "$FRONT/ng" \
 --es-source "$ES" --iconic-theme "$THEME" --native-launcher "$OUT/native-galaxy-launch" \
 --native-launcher-sha256 "$LSHA"
unzip -tq "$OUT/ng/script.emuelec.masqelec-1.0.57.zip"
sha256sum "$OUT/ng/script.emuelec.masqelec-1.0.57.zip"
if [[ -n "${NE_BASE:-}" ]]; then
    printf '%s  %s\n' \
      191428e0d0195ffe1ced4f7d27623bcd07fbc1a262f1ea6e11276669aceb2efc "$NE_BASE" | sha256sum -c -
    sdk_run_host "$HOST_PYTHON" tools/repackage-r29.py ne "$NE_BASE" "$OUT/ne" --frontend-build "$FRONT/ne" \
     --es-source "$ES" --iconic-theme "$THEME"
    unzip -tq "$OUT/ne/script.emuelec.masqelec-1.0.57.zip"
    sha256sum "$OUT/ne/script.emuelec.masqelec-1.0.57.zip"
else
    echo "E3B_NE_PACKAGE=PENDING_EXPLICIT_BASE"
fi
echo "E3B_NG_PACKAGE=PASS"
echo "E3B_PHYSICAL=HOLD"
echo "PRODUCTION=HOLD"
echo "OUTPUT=$OUT"
