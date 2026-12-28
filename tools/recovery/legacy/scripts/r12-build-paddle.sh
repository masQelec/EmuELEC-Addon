#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
source scripts/cross-env.sh ne
dest=build/r12-paddle
sdl="$lab/build/r09-a5b-sdl-ne/prefix"
mkdir -p "$dest"
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -march=armv8-a \
    -I "$sdl/include/SDL2" experiments/r12-paddle/main.c \
    -L "$sdl/lib" -Wl,-rpath-link,"$lab/build/r12-mali" -lSDL2 -o "$dest/paddle"
readelf -W -h -l -d -V "$dest/paddle"
(cd "$dest" && sha256sum paddle > SHA256SUMS)
