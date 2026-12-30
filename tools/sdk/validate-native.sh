#!/bin/bash
set -euo pipefail
here=$(cd -- "$(/usr/bin/dirname -- "$0")" && pwd)
source "$here/env.sh"
case "${1:-}" in
  "") sdk_env ng-native ;;
  --selected) sdk_host_env ;;
  *) exit 2 ;;
esac
: "${CC:?selected ARM64 compiler}"
: "${R18_SECCOMP_PREFIX:?selected static seccomp prefix}"
: "${NATIVE_PRIVATE_LIB:?selected private glibc prefix}"
for path in "$CC" "$R18_SECCOMP_PREFIX" "$NATIVE_PRIVATE_LIB"; do
    [[ "$path" == /* ]] || exit 1
done
[[ "$("$CC" -dumpmachine)" == aarch64-libreelec-linux-gnu &&
   "$("$CC" -dumpfullversion)" == 13.2.0 ]]
(cd "$SDK_ROOT/sources" && sha256sum -c "$here/native-sources.sha256")
test -f "$R18_SECCOMP_PREFIX/include/seccomp.h"
for name in crt1.o crti.o crtn.o libc.a; do test -f "$NATIVE_PRIVATE_LIB/$name"; done
lib="$NATIVE_PRIVATE_LIB/../../lib64/libc.so.6"
LC_ALL=C readelf -h "$lib" | grep 'Machine:.*AArch64'
LC_ALL=C readelf -n "$lib" | grep 'ABI: 4.9.0'
for archive in "$R18_SECCOMP_PREFIX/lib/libseccomp.a" "$NATIVE_PRIVATE_LIB/libc.a"; do
    LC_ALL=C readelf -h "$archive" | awk '/Machine:/ {if ($2!="AArch64") bad=1; n++} END {exit (bad || !n)}'
done
# Different valid builds are new candidates, not falsely accredited as the old one.
hash=$(sha256sum "$R18_SECCOMP_PREFIX/lib/libseccomp.a" | cut -d' ' -f1)
echo "LIBSECCOMP_SHA256=$hash"
if [[ "$hash" == e67670dd959bf58604543d84b6f411848e2b08629e8dfb208bb33eb59913eb46 ]]; then
 echo "LIBSECCOMP_OBSERVED_MATCH=PASS"
else
 echo "LIBSECCOMP_OBSERVED_MATCH=NEW_BUILD_REQUIRES_REVIEW"
fi
# An independently reviewed new build can be explicitly pinned. Never
# silently accept the just-computed digest as the expected value.
expected=${EXPECTED_SECCOMP_SHA256:-e67670dd959bf58604543d84b6f411848e2b08629e8dfb208bb33eb59913eb46}
[[ "$expected" =~ ^[0-9a-f]{64}$ && "$hash" == "$expected" ]] || exit 1
echo "SDK_NATIVE_ABI=PASS"
