#!/usr/bin/env bash
# Build the two frontends from pinned sources, package the accredited NG base.
# Never deploy or touch physical devices.
set -euo pipefail
umask 022
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $# != 5 ]]; then
    echo "Usage: $0 BUILD_ROOT NG_1.0.35_ZIP ES_SOURCE ICONIC_ZIP NEW_OUTPUT_DIR" >&2
    exit 2
fi
L=$(realpath -e "$1")
NG=$(realpath -e "$2")
E=$(realpath -e "$3")
T=$(realpath -e "$4")
O=$(realpath -m "$5")
cd "$R"
test -z "$(git status --porcelain)"
test ! -e "$O"
export EMUELEC_ES_SOURCE="$E"
export PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests"
export PYTHONDONTWRITEBYTECODE=1
printf '%s  %s\n' 588558d64c41304cc5dbf452417d6efb8049f994198719e66340091ce67d6a3a "$NG" | sha256sum -c -
printf '%s  %s\n' 02dff428ae90ed8829a28722cfb58d20f416a20d2ca5d1f6ed7e6215aa13c84e "$T" | sha256sum -c -
python3 -m unittest discover -s tests
mkdir -p "$(dirname "$O")"
mkdir "$O"
for arch in ng ne; do
    python3 tools/build-emulationstation.py "$arch" "$O/frontend" \
        --lab-root "$L" --es-source "$E" --jobs "${JOBS:-4}"
done
python3 tools/repackage-r28-fix.py "$NG" "$O/ng" \
    --frontend-build "$O/frontend/ng" --es-source "$E" --iconic-theme "$T"
(
    cd "$O/ng"
    sha256sum -c script.emuelec.masqelec-1.0.36.zip.sha256
)
echo "R28_FIX_NE_PACKAGE=PENDING_MISSING_BASE"
echo "OUTPUT=$O"
echo "R28_FIX_1_0_36_NG_CANDIDATE=PASS"
