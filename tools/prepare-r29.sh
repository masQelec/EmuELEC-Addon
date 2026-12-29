#!/usr/bin/env bash
# Build the two pinned native frontends and available candidate packages. No deploy.
set -euo pipefail
umask 022
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $# != 5 && $# != 6 ]]; then
    echo "Usage: $0 BUILD_ROOT NG_1.0.36_ZIP ES_SOURCE FINAL_ICONIC_ZIP NEW_OUTPUT_DIR [NE_1.0.31_ZIP]" >&2
    exit 2
fi
L=$(realpath -e "$1")
NG=$(realpath -e "$2")
E=$(realpath -e "$3")
T=$(realpath -e "$4")
O=$(realpath -m "$5")
NE=${6:-}
cd "$R"
test -z "$(git status --porcelain)"
test ! -e "$O"
export EMUELEC_ES_SOURCE="$E"
export PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests"
export PYTHONDONTWRITEBYTECODE=1
printf '%s  %s\n' f2ef98d6670490338bb69c952be3accddd816392379001b091fa10f84399babc "$NG" | sha256sum -c -
printf '%s  %s\n' 1981933f1233fee71a9e3e3bbbf164f5455ef6f9742e2d0e34953126cb97eebb "$T" | sha256sum -c -
if [[ -n "$NE" ]]; then
    NE=$(realpath -e "$NE")
    printf '%s  %s\n' 191428e0d0195ffe1ced4f7d27623bcd07fbc1a262f1ea6e11276669aceb2efc "$NE" | sha256sum -c -
fi
python3 -m unittest discover -s tests
mkdir -p "$(dirname "$O")"
mkdir "$O"
for arch in ng ne; do
    python3 tools/build-emulationstation.py "$arch" "$O/frontend" \
        --lab-root "$L" --es-source "$E" --jobs "${JOBS:-4}"
done
python3 tools/repackage-r29.py ng "$NG" "$O/ng" \
    --frontend-build "$O/frontend/ng" --es-source "$E" --iconic-theme "$T"
if [[ -n "$NE" ]]; then
    python3 tools/repackage-r29.py ne "$NE" "$O/ne" \
        --frontend-build "$O/frontend/ne" --es-source "$E" --iconic-theme "$T"
else
    echo R29_NE_PACKAGE=PENDING_MISSING_BASE
fi
echo "OUTPUT=$O"
echo R29_PRODUCTION_DOWNLOADS=DISABLED
