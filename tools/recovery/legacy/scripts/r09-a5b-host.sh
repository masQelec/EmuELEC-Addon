#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
root=$PWD
stage="$root/build/r09-a5b-host"
mkdir -p "$stage"
seccomp=$(cat build/r09-a2c-host/source.path)
for variant in original candidate; do
    src=$(mktemp -d "$stage/$variant-XXXXXX")
    tar -xf sources/SDL2-2.32.10.tar.gz --strip-components=1 -C "$src"
    if [[ $variant == candidate ]]; then
        patch -d "$src" -p1 --fuzz=0 < audit/r03/0001-mali-fbdev-add-driver.patch
        patch -d "$src" -p1 --fuzz=0 < audit/r09-a5b/sdl-kodielec-input.patch
    fi
    cmake -G Ninja -S "$src" -B "$src/build" -DSDL_STATIC=ON -DSDL_SHARED=OFF \
        -DSDL_TEST=OFF -DSDL_TESTS=OFF -DSDL_X11=OFF -DSDL_WAYLAND=OFF -DSDL_KMSDRM=OFF -DSDL_MALI=OFF
    cmake --build "$src/build" --target SDL2-static --parallel 2
    cc -std=c11 -O2 -Wall -Wextra -Werror -I runtime/security -I "$seccomp/stage/usr/include" \
        -I "$src/include" tests/r09-a5b-udev-lab.c "$src/build/libSDL2.a" \
        "$seccomp/stage/usr/lib/libseccomp.a" -lm -ldl -lpthread -o "$stage/$variant"
done
for mode in A B C; do
    echo "=== $mode ==="
    if [[ $mode == C ]]; then "$stage/candidate" "$mode"; else "$stage/original" "$mode"; fi
done
