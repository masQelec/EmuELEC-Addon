#!/bin/bash
# Manual source candidate only. No installation, cloud marker or publication.
set -euo pipefail
R=$(cd -- "$(/usr/bin/dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$R"
source tools/sdk/env.sh
sdk_host_env
test -z "$(git status --porcelain)"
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
FRONT="${FRONTEND_BUILD:-$G/emuelec-artifacts/r26-n23-e3-a2-20261230-151212/frontend}"
THEME="${ICONIC_THEME:-$HOME/Downloads/EmuELEC-Themes/iconic-es.zip}"
NG="${NG_BASE:-$G/emuelec-artifacts/r28-fix-1.0.36-20261228-190608/ng/script.emuelec.masqelec-1.0.36.zip}"
# NE base is intentionally explicit: do not select an arbitrary ZIP.
OUT="${OUT:-$G/emuelec-artifacts/r26-n23-e3-b-$(date +%Y%m%d-%H%M%S)}"
test ! -e "$OUT"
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
 1981933f1233fee71a9e3e3bbbf164f5455ef6f9742e2d0e34953126cb97eebb "$THEME" \
 6212a5870c194a47c42452c3963388b5e4e1201f6ee34fdf17bad8c2cc200967 "$FRONT/ng/emulationstation" | sha256sum -c -
# Independently verify the fixed engine against the historical ZIP before
# launcher reuse/build and repackage. No file is extracted by this probe.
sdk_run_host "$HOST_PYTHON" tools/audit-native-engine.py 1.0.36 "$NG" | tee "$OUT/native-engine-provenance.log"
if [[ -n "${NATIVE_LAUNCHER_REUSE:-}" ]]; then
    # FIX2/FIX3 only change Python and version metadata. No C/ELF changes.
    printf '%s  %s\n' 164f17f8884dd0280e48b51352e72abff6cfe95af02fa69f1d7e726d938193cc \
        "$NATIVE_LAUNCHER_REUSE" | sha256sum -c -
    install -m755 "$NATIVE_LAUNCHER_REUSE" "$OUT/native-galaxy-launch"
    echo "NATIVE_LAUNCHER_REUSED=PASS" | tee "$OUT/native-launcher-build.log"
else
    bash tools/build-native-launcher.sh "$OUT/native-galaxy-launch" | tee "$OUT/native-launcher-build.log"
fi
LSHA=$(sha256sum "$OUT/native-galaxy-launch" | cut -d' ' -f1)
sdk_run_host "$HOST_PYTHON" tools/repackage-r29.py ng "$NG" "$OUT/ng" --frontend-build "$FRONT/ng" \
 --es-source "$ES" --iconic-theme "$THEME" --native-launcher "$OUT/native-galaxy-launch" \
 --native-launcher-sha256 "$LSHA"
unzip -tq "$OUT/ng/script.emuelec.masqelec-1.0.46.zip"
sha256sum "$OUT/ng/script.emuelec.masqelec-1.0.46.zip"
if [[ -n "${NE_BASE:-}" ]]; then
    printf '%s  %s\n' \
      191428e0d0195ffe1ced4f7d27623bcd07fbc1a262f1ea6e11276669aceb2efc "$NE_BASE" \
      20175555bde3c99ad9b021ed20dc7cf42fd743856301ba32a2a20a10e4c363c9 "$FRONT/ne/emulationstation" | sha256sum -c -
    sdk_run_host "$HOST_PYTHON" tools/repackage-r29.py ne "$NE_BASE" "$OUT/ne" --frontend-build "$FRONT/ne" \
     --es-source "$ES" --iconic-theme "$THEME"
    unzip -tq "$OUT/ne/script.emuelec.masqelec-1.0.46.zip"
    sha256sum "$OUT/ne/script.emuelec.masqelec-1.0.46.zip"
else
    echo "E3B_NE_PACKAGE=PENDING_EXPLICIT_BASE"
fi
echo "E3B_NG_PACKAGE=PASS"
echo "E3B_PHYSICAL=HOLD"
echo "PRODUCTION=HOLD"
echo "OUTPUT=$OUT"
