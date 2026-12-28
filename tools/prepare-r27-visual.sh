#!/usr/bin/env bash
# Build the two visual candidates against explicitly supplied accredited ZIPs.
# Never installs, deletes inputs, or starts/stops a physical device.
set -euo pipefail
umask 022
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $# != 4 ]]; then
    echo "Usage: $0 LAB_ROOT R26_NG_ZIP R26_NE_ZIP NEW_OUTPUT_DIR" >&2
    exit 2
fi
L=$(realpath "$1")
NG=$(realpath "$2")
NE=$(realpath "$3")
O=$(realpath -m "$4")
cd "$R"
test -z "$(git status --porcelain)"
grep -q 'version="1.0.33"' addon/addon.xml
test -d "$L/build/r13-es"
mkdir "$O"
export PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests"
/usr/bin/python3 -m unittest discover -s tests
for arch in ng ne; do
    /usr/bin/python3 tools/build-emulationstation.py "$arch" "$O/frontend" --lab-root "$L"
    if [[ $arch == ng ]]; then base=$NG; else base=$NE; fi
    /usr/bin/python3 tools/repackage-r27.py "$arch" "$base" "$O/$arch" --frontend-build "$O/frontend/$arch"
done
echo "R27_1_0_33_CANDIDATES=PASS"
