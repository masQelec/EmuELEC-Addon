#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out=${SDL_OUT:-"$lab/build/r03-$1"}
mkdir -p "$out/tmp"
export TMPDIR="$out/tmp"
archive=SDL2-2.32.10.tar.gz
(cd "$lab/sources" && awk -v file="$archive" '$2==file' SHA256SUMS | sha256sum -c -)
src=$(mktemp -d "$out/source-XXXXXX")
tar -xf "$lab/sources/$archive" --strip-components=1 -C "$src"
patch="$lab/audit/r03/0001-mali-fbdev-add-driver.patch"
printf '78451f19dc954cb19e9d68a63fd9f7c043a4db5fc7336448eb93ce096e2ca3c2  %s\n' "$patch" | sha256sum -c -
patch -d "$src" -p1 --fuzz=0 < "$patch"
patch -d "$src" -p1 --fuzz=0 < "$lab/audit/r03/0002-sdl-shared-library-detection.patch"
if [[ -n ${SDL_EXTRA_PATCH:-} ]]; then
    patch -d "$src" -p1 --fuzz=0 < "$SDL_EXTRA_PATCH"
fi
cmake -S "$src" -B "$src/build" -G Ninja "${cross[@]}" \
  -DCMAKE_INSTALL_PREFIX="$out/prefix" -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_BUILD_TYPE=Release "-DCMAKE_C_FLAGS=-ffile-prefix-map=$src=/usr/src/SDL2" \
  -DSDL_MALI=ON -DSDL_KMSDRM=OFF -DSDL_X11=OFF -DSDL_WAYLAND=OFF -DSDL_OPENGLES=ON \
  -DSDL_OPENGL=OFF -DSDL_VULKAN=OFF -DSDL_STATIC=OFF -DSDL_SHARED=ON -DSDL_ALSA=ON \
  -DSDL_ALSA_SHARED=ON -DSDL_PULSEAUDIO=ON -DSDL_GCC_ATOMICS=ON \
  -DSDL_VIVANTE=OFF -DSDL_DIRECTFB=OFF -DSDL_TEST=OFF -DSDL_TESTS=OFF
config="$src/build/include-config-release/SDL2/SDL_config.h"
grep -E '^#define (SDL_VIDEO_DRIVER_MALI|SDL_VIDEO_OPENGL_EGL|SDL_VIDEO_OPENGL_ES2|SDL_AUDIO_DRIVER_ALSA|SDL_AUDIO_DRIVER_PULSEAUDIO|HAVE_GCC_ATOMICS)' "$config" | tee "$out/features.txt"
for flag in SDL_VIDEO_DRIVER_MALI SDL_VIDEO_OPENGL_EGL SDL_VIDEO_OPENGL_ES2 SDL_AUDIO_DRIVER_ALSA SDL_AUDIO_DRIVER_ALSA_DYNAMIC SDL_AUDIO_DRIVER_PULSEAUDIO HAVE_GCC_ATOMICS; do
  grep -q "^#define $flag " "$config"
done
cmake --build "$src/build" --parallel "$jobs"
cmake --install "$src/build"
readelf -h -A -d -V "$out/prefix/lib/libSDL2-2.0.so.0" > "$out/sdl.elf.txt"
