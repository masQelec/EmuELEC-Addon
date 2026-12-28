#!/usr/bin/env bash
# Build the two frontends from source; package only available accredited R26 ZIPs.
# Never installs, deletes inputs, or starts/stops a physical device.
set -euo pipefail
umask 022
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $# != 4 ]]; then
    echo "Usage: $0 BUILD_ROOT R26_NG_ZIP R26_NE_ZIP_OR_- NEW_OUTPUT_DIR" >&2
    exit 2
fi
L=$(realpath "$1")
NG=$(realpath "$2")
NE=$3
if [[ $NE != - ]]; then NE=$(realpath "$NE"); fi
O=$(realpath -m "$4")
cd "$R"
test -z "$(git status --porcelain)"
grep -q 'version="1.0.33"' addon/addon.xml
E=${EMUELEC_ES_SOURCE:-$L/build/r13-es}
if [[ ! -d $E ]]; then E="$L/../emuelec-emulationstation"; fi
export EMUELEC_ES_SOURCE=$(realpath "$E")
export PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests"
export PYTHONDONTWRITEBYTECODE=1
# Fail before compiling if any supplied input ZIP is unaccredited.
printf '%s  %s\n' bd9107af98ff8a1a8767395c1c75dad4dc6e1fd63681f6ff0c68e388397df4e7 "$NG" | sha256sum -c -
if [[ $NE != - ]]; then
    printf '%s  %s\n' 191428e0d0195ffe1ced4f7d27623bcd07fbc1a262f1ea6e11276669aceb2efc "$NE" | sha256sum -c -
fi
/usr/bin/python3 -m unittest discover -s tests
mkdir "$O"
for arch in ng ne; do
    /usr/bin/python3 tools/build-emulationstation.py "$arch" "$O/frontend" \
        --lab-root "$L" --es-source "$EMUELEC_ES_SOURCE" --jobs "${JOBS:-4}"
    if [[ $arch == ng ]]; then base=$NG; else base=$NE; fi
    if [[ $base == - ]]; then
        echo "R27_NE_PACKAGE=PENDING_MISSING_BASE"
        continue
    fi
    /usr/bin/python3 tools/repackage-r27.py "$arch" "$base" "$O/$arch" --frontend-build "$O/frontend/$arch"
    echo "R27_${arch^^}_PACKAGE=PASS"
done
if [[ $NE != - ]]; then
    echo "R27_1_0_33_CANDIDATES=PASS"
else
    echo "R27_1_0_33_NG_CANDIDATE=PASS"
fi
