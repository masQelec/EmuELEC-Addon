#!/bin/bash
# Use the accredited R12 ARM64 toolchain and static libseccomp.
set -euo pipefail
out=${1:?output path}
: "${CC:?Path to accredited AArch64 cross GCC}"
: "${R18_SECCOMP_PREFIX:?Verified AArch64 libseccomp prefix}"
: "${NATIVE_PRIVATE_LIB:?R12 glibc private sysroot usr/lib64}"
tools=$(cd -- "$(dirname -- "$0")" && pwd)
test ! -e "$out"
test -f "$R18_SECCOMP_PREFIX/lib/libseccomp.a"
export LC_ALL=C CCACHE_DISABLE=1
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -static -no-pie \
  -B"$NATIVE_PRIVATE_LIB/" -I "$R18_SECCOMP_PREFIX/include" \
  "$tools/src/native-galaxy-launch.c" "$R18_SECCOMP_PREFIX/lib/libseccomp.a" \
  -L "$NATIVE_PRIVATE_LIB" -Wl,-z,noexecstack -o "$out"
readelf -W -h -l "$out"
sha256sum "$out"
