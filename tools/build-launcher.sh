#!/usr/bin/env bash
# Relink only the launcher with the frozen GCC and libseccomp.
set -euo pipefail
lab=$(cd -- "$(dirname -- "$0")" && pwd)
arch=${1:?ng, ng-dual or ne}
out=${2:?output path}
: "${CC:?Path to cross GCC}"
: "${STRIP:?Path to cross strip}"
: "${R18_SECCOMP_PREFIX:?Verified libseccomp staging prefix}"
case "$arch" in
  ng) flags=(-DR20_NG_PROFILE_B) ;;
  ng-dual) flags=(-DR20_NG_PROFILE_B -DMASQELEC_NG_DUAL_ABI) ;;
  ne) flags=() ;;
  *) exit 2 ;;
esac
test ! -e "$out"
export LC_ALL=C CCACHE_DISABLE=1
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIE -pie -fstack-protector-strong \
    "${flags[@]}" -I "$R18_SECCOMP_PREFIX/include" "$lab/src/seccomp-launch.c" \
    -L "$R18_SECCOMP_PREFIX/lib" \
    -Wl,-z,relro,-z,now,-z,noexecstack,--enable-new-dtags,-rpath,'$ORIGIN/../lib' \
    -lseccomp -o "$out"
"$STRIP" --strip-debug "$out"
