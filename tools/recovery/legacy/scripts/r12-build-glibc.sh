#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
source scripts/cross-env.sh ne
archive="$lab/../KodiELEC/sources/glibc/glibc-44f757a6364a546359809d48c76b3debd26e77d4.tar.gz"
echo "9acdc19250bc6872265ec77eb9347cc0def5535c6017b0465385bce16bbbe619  $archive" | sha256sum -c
dest=$(mktemp -d "$lab/build/r12-glibc-XXXXXX")
mkdir "$dest/source" "$dest/obj" "$dest/sysroot"
tar -xf "$archive" -C "$dest/source" --strip-components=1
cd "$dest/obj"
BUILD_CC=gcc CC="$CC" CXX="$CXX" CFLAGS='-O2 -g0 -march=armv8-a' \
  "$dest/source/configure" --build="$(gcc -dumpmachine)" --host="$tuple" \
  --prefix=/usr --with-headers="$sysroot/usr/include" --enable-kernel=4.9.0 \
  --disable-werror --disable-profile --without-selinux
make -j "$jobs"
make install DESTDIR="$dest/sysroot"
find "$dest/sysroot" -name libc.so.6 -exec readelf -Wn {} \;
printf '%s\n' "$dest" > "$lab/build/r12-glibc.path"
