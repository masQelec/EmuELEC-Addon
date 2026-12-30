#!/bin/bash
# Export only source + SDK installed prefixes. No credentials, port data or game saves.
set -euo pipefail
here=$(cd -- "$(/usr/bin/dirname -- "$0")" && pwd)
source "$here/env.sh"
sdk_env ng-native
bash "$here/validate-native.sh" --selected
out=${1:?new output directory}
mkdir "$out"
out=$(realpath "$out")
# The source manifest and full archive hash travel separately.
cp "$here/"{native-sources.sha256,evidence.json} "$out/"
{
  "$CC" --version
  "$CC" -dumpmachine
  sha256sum "$CC" "$NATIVE_PRIVATE_LIB/libc.a" "$R18_SECCOMP_PREFIX/lib/libseccomp.a"
} > "$out/build-provenance.txt"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$SDK_ROOT" -cf - \
 sources/glibc-44f757a6364a546359809d48c76b3debd26e77d4.tar.gz \
 sources/libseccomp-2.6.2.tar.gz ng-native/glibc/sysroot ng-native/libseccomp/stage | gzip -n > "$out/emuelec-sdk-native.tar.gz"
(cd "$out" && sha256sum emuelec-sdk-native.tar.gz native-sources.sha256 evidence.json build-provenance.txt > SHA256SUMS)
echo "SDK_EXPORT=$out"
