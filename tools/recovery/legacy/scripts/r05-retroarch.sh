#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r05-$1"
sdl="$lab/build/r03-$1/prefix"
mkdir -p "$out/tmp" "$out/prefix/bin" "$out/tools"
export TMPDIR="$out/tmp"
archive=RetroArch-850cc561968846b08a268421bf904d680724f303.tar.gz
(cd "$lab/sources" && awk -v file="$archive" '$2==file' SHA256SUMS | sha256sum -c -)
src=$(mktemp -d "$out/source-XXXXXX")
tar -xf "$lab/sources/$archive" --strip-components=1 -C "$src"
export R05_SDL_PREFIX="$sdl"
cat > "$out/tools/pkg-config" <<'WRAPPER'
#!/usr/bin/env bash
for argument in "$@"; do
  if [[ $argument == sdl2 ]]; then
    export PKG_CONFIG_SYSROOT_DIR= PKG_CONFIG_LIBDIR="$R05_SDL_PREFIX/lib/pkgconfig"
    break
  fi
done
exec /usr/bin/pkg-config "$@"
WRAPPER
chmod +x "$out/tools/pkg-config"
export PATH="$out/tools:$PATH" PKG_CONFIG="$out/tools/pkg-config"
export PKG_CONF_PATH="$PKG_CONFIG"
export CFLAGS="--sysroot=$sysroot -O2"
export CXXFLAGS="$CFLAGS"
export LDFLAGS="--sysroot=$sysroot -Wl,-rpath-link,$sysroot/usr/lib"
cd "$src"
./configure --host="$tuple" --prefix=/usr \
  --enable-mali_fbdev --enable-egl --enable-opengles --enable-alsa --enable-udev \
  --enable-sdl2 --disable-kms --disable-qt --disable-x11 --disable-wayland \
  --disable-vulkan --disable-opengl --disable-opengl1 --disable-opengl_core \
  --disable-discord --disable-ffmpeg --disable-accessibility --disable-online_updater
cp config.log "$out/config.log"
for flag in MALI_FBDEV EGL OPENGLES ALSA UDEV SDL2; do
  grep -Ei "^HAVE_${flag}[[:space:]]*=[[:space:]]*1" config.mk
done
make -j"$jobs" SDL2_LIBS="-L$sdl/lib -lSDL2"
install -m 755 retroarch "$out/prefix/bin/retroarch"
readelf -h -A -l -d -V -Ws "$out/prefix/bin/retroarch" > "$out/retroarch.elf.txt"
if grep -Eq "\((RUNPATH|RPATH)\)" "$out/retroarch.elf.txt"; then
  echo "Ruta de bibliotecas embebida inesperada" >&2
  exit 1
fi
printf '%s\n' "$src" > "$out/source.path"
