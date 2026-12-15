#!/usr/bin/env bash
# Relink the frozen FIX3/FIX4 launcher with the original toolchain and libseccomp.
set -euo pipefail
lab=$(cd -- "$(dirname -- "$0")" && pwd)
arch=${1:?ng or ne}
out=${2:?output path}
: "${CC:?Path to the original cross GCC}"
: "${STRIP:?Path to the original cross strip}"
: "${R18_SECCOMP_PREFIX:?Original libseccomp staging prefix}"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
source="$lab/runtime/seccomp-launch.c"
case "$arch" in
  ng)
    python3 - "$source" "$tmp/ng.c" <<'PY'
from pathlib import Path
import sys
src = Path(sys.argv[1]).read_text()
line = "            bool display = has_fb && number == fb.st_rdev;\n"
assert src.count(line) == 1
Path(sys.argv[2]).write_text(src.replace(line, line + "            display |= major_no == 29 && minor_no >= 1 && minor_no <= 3;\n"))
PY
    source="$tmp/ng.c"
    expected=b1c8b292e31e69ef831d9f324bd761a46cc8caf2e09d8775a9ef389ea32e187f
    ;;
  ne) expected=96de7da96e85988d45931f3dfdf4f2e0872e0ef04cf20ac342a15c2ba99d6c24;;
  *) exit 2;;
esac
test ! -e "$out"
export LC_ALL=C CCACHE_DISABLE=1
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIE -pie -fstack-protector-strong \
    -I "$R18_SECCOMP_PREFIX/include" "$source" -L "$R18_SECCOMP_PREFIX/lib" \
    -Wl,-z,relro,-z,now,-z,noexecstack,--enable-new-dtags,-rpath,'$ORIGIN/../lib' \
    -lseccomp -o "$tmp/launcher"
"$STRIP" --strip-debug "$tmp/launcher"
printf '%s  %s\n' "$expected" "$tmp/launcher" | sha256sum --strict -c -
install -m 755 "$tmp/launcher" "$out"
