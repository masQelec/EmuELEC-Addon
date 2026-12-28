#!/usr/bin/env bash
# Build the two frontends, package from the accredited NG 1.0.33 only.
# No deployment, device access or service operation.
set -euo pipefail
umask 022
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $# != 3 ]]; then
    echo "Usage: $0 BUILD_ROOT ACCREDITED_NG_1.0.33_ZIP NEW_OUTPUT_DIR" >&2
    exit 2
fi
L=$(realpath "$1")
NG=$(realpath "$2")
O=$(realpath -m "$3")
cd "$R"
test -z "$(git status --porcelain)"
grep -q 'version="1.0.34"' addon/addon.xml
E=${EMUELEC_ES_SOURCE:-$L/build/r13-es}
if [[ ! -d $E ]]; then E="$L/../emuelec-emulationstation"; fi
export EMUELEC_ES_SOURCE=$(realpath "$E")
export PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests"
export PYTHONDONTWRITEBYTECODE=1
printf '%s  %s\n' cfa021a9a2069ad050d0dfa73d31968c10e7e1653abbb3bbafada18314d1736f "$NG" | sha256sum -c -
/usr/bin/python3 -m unittest discover -s tests
mkdir "$O"
for arch in ng ne; do
    /usr/bin/python3 tools/build-emulationstation.py "$arch" "$O/frontend" \
        --lab-root "$L" --es-source "$EMUELEC_ES_SOURCE" --jobs "${JOBS:-4}"
    if [[ $arch == ng ]]; then
        /usr/bin/python3 tools/repackage-r27-fix.py "$NG" "$O/ng" \
            --frontend-build "$O/frontend/ng"
        echo "R27_FIX_NG_PACKAGE=PASS"
    else
        echo "R27_FIX_NE_PACKAGE=PENDING_MISSING_BASE"
    fi
done
echo "R27_1_0_34_NG_CANDIDATE=PASS"
