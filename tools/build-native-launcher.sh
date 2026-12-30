#!/bin/bash
# Use the accredited R12 ARM64 toolchain and static libseccomp.
set -euo pipefail
out=${1:?output path}
: "${CC:?Path to accredited AArch64 cross GCC}"
: "${R18_SECCOMP_PREFIX:?Verified AArch64 libseccomp prefix}"
: "${NATIVE_PRIVATE_LIB:?R12 glibc private sysroot usr/lib64}"
tools=$(cd -- "$(/usr/bin/dirname -- "$0")" && pwd)
source "$tools/sdk/env.sh"
sdk_host_env
test ! -e "$out"
test -f "$R18_SECCOMP_PREFIX/lib/libseccomp.a"
export LC_ALL=C CCACHE_DISABLE=1
test "$("$CC" -dumpmachine | cut -d- -f1)" = aarch64
trace="$out.link.log"
test ! -e "$trace"
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -static -no-pie \
  -B"$NATIVE_PRIVATE_LIB/" -I "$R18_SECCOMP_PREFIX/include" \
  "$tools/src/native-galaxy-launch.c" "$R18_SECCOMP_PREFIX/lib/libseccomp.a" \
  -L "$NATIVE_PRIVATE_LIB" -Wl,-t,-z,noexecstack -o "$out" > "$trace"
for name in crt1.o crti.o crtn.o libc.a; do
    grep -Fx "$NATIVE_PRIVATE_LIB/$name" "$trace" >/dev/null
done
readelf -W -n "$out" | grep 'ABI: 4.9.0'
if readelf -W -l "$out" | grep -q INTERP; then exit 1; fi
readelf -W -h -l "$out"
sha256sum "$out"
