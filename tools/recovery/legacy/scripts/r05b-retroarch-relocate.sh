#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r05b-$1/retroarch"
mkdir -p "$out/bin" "$out/include"
sdl="$lab/build/r03-$1/prefix"
src=${2:-$(cat "$lab/build/r05-$1/source.path")}
cd "$src"
mapfile -t sources < <(rg -l '\b(CORE_INFO_DIR|GLOBAL_CONFIG_DIR|FILTERS_DIR|ASSETS_DIR)\b' -g '*.c')
force=()
for file in "${sources[@]}"; do force+=(-W "$file"); done
make -j"$jobs" "${force[@]}" GLOBAL_CONFIG_DIR=/etc ASSETS_DIR=/usr/share/retroarch \
  FILTERS_DIR=/usr/share/retroarch CORE_INFO_DIR=/usr/share/retroarch \
  SDL2_LIBS="-L$sdl/lib -lSDL2" retroarch
install -m 755 retroarch "$out/bin/"
install -m 644 libretro-common/include/libretro.h "$out/include/"
install -m 644 COPYING "$out/COPYING"
