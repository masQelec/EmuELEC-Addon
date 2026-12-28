#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
source scripts/cross-env.sh ne
dest=build/r12-probes
sdl="$lab/build/r09-a5b-sdl-ne/prefix"
mkdir -p "$dest"
common=(-std=c11 -O2 -Wall -Wextra -Werror -march=armv8-a)
"$sdk/bin/$tuple-as" -march=armv8-a tests/r12-aarch64-abi.S -o "$dest/abi-static.o"
"$CC" -nostdlib -static -no-pie -Wl,-z,noexecstack "$dest/abi-static.o" -o "$dest/abi-static"
"$CC" "${common[@]}" -static tests/r12-aarch64-hello.c -o "$dest/hello-static"
"$CC" "${common[@]}" tests/r12-aarch64-hello.c -o "$dest/hello-dynamic"
"$CC" "${common[@]}" -I "$sdl/include/SDL2" tests/r12-aarch64-sdl.c \
  -L "$sdl/lib" -Wl,-rpath-link,"$sysroot/usr/lib" -Wl,-rpath-link,"$lab/build/r12-mali" -lSDL2 -o "$dest/sdl-gles2"
readelf -W -h -l -d -V "$dest"/{abi-static,hello-static,hello-dynamic,sdl-gles2}
(cd "$dest" && sha256sum abi-static hello-static hello-dynamic sdl-gles2 > SHA256SUMS)
