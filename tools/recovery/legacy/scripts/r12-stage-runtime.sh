#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
source scripts/cross-env.sh ne
private=$(cat build/r12-glibc.path)
[[ $private == "$lab"/build/r12-glibc-* ]]
dest=$(mktemp -d "$lab/build/r12-runtime-XXXXXX")
mkdir "$dest/lib" "$dest/bin"
lookup() {
    local name=$1
    find "$private/sysroot" \( -type f -o -type l \) -name "$name" -print -quit
}
for name in ld-linux-aarch64.so.1 libc.so.6 libm.so.6 libdl.so.2 libpthread.so.0 librt.so.1; do
    source_path=$(lookup "$name")
    [[ -n $source_path ]]
    install -m755 "$source_path" "$dest/lib/$name"
done
for name in libasound.so.2 libudev.so.1 libstdc++.so.6; do
    install -m755 "$sysroot/usr/lib/$name" "$dest/lib/$name"
done
install -m755 "$("$CC" -print-file-name=libgcc_s.so.1)" "$dest/lib/libgcc_s.so.1"
install -m755 build/r09-a5b-sdl-ne/prefix/lib/libSDL2-2.0.so.0 "$dest/lib/libSDL2-2.0.so.0"
install -m755 build/r09-a2c-ne/lib/libseccomp.so.2 "$dest/lib/libseccomp.so.2"
seccomp_build=$(cat build/r09-a2c-ne/source.path)
[[ $seccomp_build == "$lab"/build/r09-a2c-ne/build-* ]]
private_lib=$(dirname "$(lookup libc.a)")
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -static -no-pie \
    -B"$private_lib/" -I "$seccomp_build/stage/usr/include" \
    runtime/security/seccomp-launch.c "$seccomp_build/stage/usr/lib/libseccomp.a" \
    -L "$private_lib" -o "$dest/bin/seccomp-probe"
readelf -Wn "$dest/bin/seccomp-probe" | grep -F 'ABI: 4.9.0'
if readelf -Wl "$dest/bin/seccomp-probe" | grep -q INTERP; then
    echo "La sonda de aislamiento debe ser estática" >&2
    exit 1
fi
echo "fe6e0f3b8617657308f073ce2225a02fd9a260798c1d2fe319ff665a4d754470  build/r12-mali/arm64-dvalin.so" | sha256sum -c
install -m755 build/r12-mali/arm64-dvalin.so "$dest/lib/libMali.so"
for name in libEGL.so.1 libGLESv2.so.2; do
    ln -s libMali.so "$dest/lib/$name"
done
for name in abi-static hello-dynamic sdl-gles2; do
    install -m755 "build/r12-probes/$name" "$dest/bin/$name"
done
for file in "$dest"/{lib,bin}/*; do
    readelf -Wh "$file" | grep -q AArch64
    readelf -Wd "$file" | sed -n 's/.*(NEEDED).*\[\([^]]*\)\].*/\1/p' | while read -r needed; do
        if [[ ! -f $dest/lib/$needed ]]; then
            printf '%s: missing %s\n' "$file" "$needed" >&2
            exit 1
        fi
    done
    printf '\n%s\n' "${file#"$dest"/}"
    readelf -W -n -l -d -V "$file" | grep -E 'OS: Linux|interpreter:|NEEDED|SONAME|RPATH|RUNPATH|Name:' || true
done
readelf -Wn "$dest/lib/libc.so.6" | grep -F 'ABI: 4.9.0'
python3 scripts/r12-audit-versions.py "$dest"
(cd "$dest" && find bin lib -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
printf '%s\n' "$dest" > build/r12-runtime.path
