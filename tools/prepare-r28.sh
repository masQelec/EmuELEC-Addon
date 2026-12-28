#!/usr/bin/env bash
# Reuse both R28 frontends. Generate an NG candidate only; never deploy.
set -euo pipefail
umask 022
R=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $# != 5 ]]; then
    echo "Usage: $0 FRONTEND_ROOT ACCREDITED_NG_1.0.33_ZIP ES_SOURCE ICONIC_ZIP NEW_OUTPUT_DIR" >&2
    exit 2
fi
B=$(realpath -e "$1")
NG=$(realpath -e "$2")
E=$(realpath -e "$3")
T=$(realpath -e "$4")
O=$(realpath -m "$5")
if [[ -f "$B/frontend/ng/frontend-build.json" ]]; then B="$B/frontend"; fi
cd "$R"
test -z "$(git status --porcelain)"
test ! -e "$O"
export EMUELEC_ES_SOURCE="$E"
export PYTHONPATH="$R/addon:$R/addon/runtime:$R/tools:$R/tests"
export PYTHONDONTWRITEBYTECODE=1
/usr/bin/python3 - "$NG" "$T" "$B" <<'PY'
import sys
from pathlib import Path
import package as pkg
import iconic_theme
import importlib.util
spec = importlib.util.spec_from_file_location("r28", Path("tools/repackage-r28.py"))
r28 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r28)
if pkg.sha(Path(sys.argv[1])) != r28.BASE_SHA:
    raise SystemExit("Unaccredited NG ZIP")
if pkg.sha(Path(sys.argv[2])) != iconic_theme.SHA256:
    raise SystemExit("Unaccredited Iconic archive")
for arch in ("ng", "ne"):
    pkg.frontend_bytes(Path(sys.argv[3]) / arch, arch)
    print(f"R28_FRONTEND_{arch.upper()}_REUSED=PASS", flush=True)
PY
mkdir -p "$(dirname "$O")"
# Keep the existing compiled binaries and base untouched.
/usr/bin/python3 -m unittest discover -s tests
mkdir "$O"
/usr/bin/python3 tools/repackage-r28.py "$NG" "$O/ng" \
    --frontend-build "$B/ng" --es-source "$E" --iconic-theme "$T"
(
    cd "$O/ng"
    sha256sum -c script.emuelec.masqelec-1.0.35.zip.sha256
)
echo "R28_NE_PACKAGE=PENDING_MISSING_BASE"
echo "OUTPUT=$O"
echo "R28_1_0_35_NG_CANDIDATE=PASS"
