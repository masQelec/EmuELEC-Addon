#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
target=${1:?ng, ne o host}
case "$target" in
    ng|ne) source scripts/cross-env.sh "$target"; host=(--host="$tuple"); strip="$sdk/bin/$tuple-strip";;
    host) CC=gcc; host=(); strip=strip; jobs=${JOBS:-2}; export LC_ALL=C;;
    *) exit 2;;
esac
(cd sources && sha256sum -c SHA256SUMS.r09-a2c)
dest="$lab/build/r09-a2c-$target"
mkdir -p "$dest"
if [[ ${2:-} == --relink ]]; then
    work=$(cat "$dest/source.path")
    [[ $work == "$dest"/build-* && -f $work/stage/usr/lib/libseccomp.a ]]
else
    work=$(mktemp -d "$dest/build-XXXXXX")
    tar -xf sources/libseccomp-2.6.2.tar.gz -C "$work" --strip-components=1
    (
        cd "$work"
        CC="$CC" CFLAGS="-O2 -g0" ./configure "${host[@]}" --prefix=/usr --enable-static --enable-shared --disable-python
        make -j "$jobs"
        make install DESTDIR="$work/stage"
    )
    printf '%s\n' "$work" > "$dest/source.path"
fi
mkdir -p "$dest/runtime" "$dest/lib" "$dest/licenses"
install -m755 "$work/stage/usr/lib/libseccomp.so.2."* "$dest/lib/libseccomp.so.2"
install -m644 "$work/LICENSE" "$dest/licenses/libseccomp-COPYING"
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIE -pie -fstack-protector-strong \
    -I "$work/stage/usr/include" runtime/security/seccomp-launch.c \
    -L "$work/stage/usr/lib" -Wl,-z,relro,-z,now,-z,noexecstack,--enable-new-dtags,-rpath,'$ORIGIN/../lib' \
    -lseccomp -o "$dest/runtime/seccomp-launch"
"$strip" --strip-debug "$dest/runtime/seccomp-launch" "$dest/lib/libseccomp.so.2"
readelf -h -A -l -d -V "$dest/runtime/seccomp-launch" "$dest/lib/libseccomp.so.2" > "$dest/elf.txt"
ls -l "$work/stage/usr/lib/libseccomp.a" "$dest/lib/libseccomp.so.2" "$dest/runtime/seccomp-launch"
