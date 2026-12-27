#!/usr/bin/env bash
set -euo pipefail
lab=$(realpath "${1:?lab}")
out=$(realpath -m "${2:?new output directory}")
export R18_SECCOMP_PREFIX=$(realpath "${3:?NG seccomp staging prefix}")
tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
test ! -e "$out"
mkdir -p "$out"
(
 cd "$lab"
 source "$lab/scripts/cross-env.sh" ng
 export STRIP="$sdk/bin/$tuple-strip"
 test -x "$STRIP"
 echo "NG_STRIP=$STRIP"
 bash "$tools/build-launcher.sh" ng-dual "$out/seccomp-launch"
)
(
 cd "$lab"
 source "$lab/scripts/cross-env.sh" ne
 "$CC" -O2 -Wall -Wextra -Werror -ffreestanding -fno-stack-protector -fno-pie -no-pie \
   -nostdlib -static -Wl,-e,_start -Wl,-z,noexecstack \
   "$tools/src/seccomp-arm64-canary.c" -o "$out/seccomp-arm64-canary"
)
python3 "$tools/ng_dual_launcher.py" "$out"
echo "NG_DUAL_LAUNCHER_BUILD=$out"
