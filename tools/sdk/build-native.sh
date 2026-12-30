#!/bin/bash
set -euo pipefail
here=$(cd -- "$(/usr/bin/dirname -- "$0")" && pwd)
source "$here/env.sh"
sdk_env ng-native
(cd "$SDK_ROOT/sources" && sha256sum -c "$here/native-sources.sha256")
jobs=${JOBS:-2}
[[ $jobs =~ ^[1-9][0-9]*$ ]]
# Build only into a new SDK root or empty target; never clobber recovered artifacts.
dest="$SDK_ROOT/ng-native"
test ! -e "$dest"
mkdir -p "$dest/glibc/"{source,obj,sysroot} "$dest/libseccomp/"{source,stage}
tar -xf "$SDK_ROOT/sources/glibc-44f757a6364a546359809d48c76b3debd26e77d4.tar.gz" -C "$dest/glibc/source" --strip-components=1
(
 export PATH="$PATH:$SDK_CROSS_BIN"
 cd "$dest/glibc/obj"
 BUILD_CC=/usr/bin/gcc CFLAGS='-O2 -g0 -march=armv8-a' "$dest/glibc/source/configure" \
   --build="$(/usr/bin/gcc -dumpmachine)" --host="$("$CC" -dumpmachine)" --prefix=/usr \
   --with-headers="$SDK_SYSROOT/usr/include" --enable-kernel=4.9.0 \
   --disable-werror --disable-profile --without-selinux
 make -j "$jobs"
 make install DESTDIR="$dest/glibc/sysroot"
)
tar -xf "$SDK_ROOT/sources/libseccomp-2.6.2.tar.gz" -C "$dest/libseccomp/source" --strip-components=1
(
 export PATH="$PATH:$SDK_CROSS_BIN"
 cd "$dest/libseccomp/source"
 CFLAGS='-O2 -g0' ./configure --host="$("$CC" -dumpmachine)" --prefix=/usr \
    --enable-static --enable-shared --disable-python
 make -j "$jobs"
 make install DESTDIR="$dest/libseccomp/stage"
)
bash "$here/validate-native.sh"
