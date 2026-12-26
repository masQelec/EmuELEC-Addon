#!/usr/bin/env bash
# Build the pinned engine in a new directory, without modifying the accredited runtime.
set -euo pipefail
arch=${1:?ng or ne}
lab=$(realpath "${2:?laboratory root}")
out=$(realpath -m "${3:?new output directory}")
case "$arch" in ng|ne) ;; *) exit 2 ;; esac
tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
test ! -e "$out"
# cross-env takes the architecture and establishes tuple, sysroot and jobs.
cd "$lab"
source "$lab/scripts/cross-env.sh" "$arch"
archive=RetroArch-850cc561968846b08a268421bf904d680724f303.tar.gz
(cd "$lab/sources" && awk -v file="$archive" '$2==file' SHA256SUMS | sha256sum -c -)
sdl="$lab/build/r03-$arch/prefix"
test -f "$sdl/lib/pkgconfig/sdl2.pc"
mkdir -p "$out/src" "$out/tmp" "$out/tools"
export TMPDIR="$out/tmp"
tar -xf "$lab/sources/$archive" --strip-components=1 -C "$out/src"
patch --batch --forward --fuzz=0 -p1 -d "$out/src" < "$tools/src/retroarch-r23.patch"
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
export PATH="$out/tools:$PATH" PKG_CONFIG="$out/tools/pkg-config" PKG_CONF_PATH="$out/tools/pkg-config"
export CFLAGS="--sysroot=$sysroot -O2" CXXFLAGS="--sysroot=$sysroot -O2"
export LDFLAGS="--sysroot=$sysroot -Wl,-rpath-link,$sysroot/usr/lib"
cd "$out/src"
./configure --host="$tuple" --prefix=/usr \
  --enable-mali_fbdev --enable-egl --enable-opengles --enable-alsa --enable-udev \
  --enable-sdl2 --disable-kms --disable-qt --disable-x11 --disable-wayland \
  --disable-vulkan --disable-opengl --disable-opengl1 --disable-opengl_core \
  --disable-discord --disable-ffmpeg --disable-accessibility --disable-online_updater
for flag in MALI_FBDEV EGL OPENGLES ALSA UDEV SDL2; do
  grep -Ei "^HAVE_${flag}[[:space:]]*=[[:space:]]*1" config.mk
done
make -j"$jobs" GLOBAL_CONFIG_DIR=/etc ASSETS_DIR=/usr/share/retroarch \
  FILTERS_DIR=/usr/share/retroarch CORE_INFO_DIR=/usr/share/retroarch \
  SDL2_LIBS="-L$sdl/lib -lSDL2" retroarch
install -m 755 retroarch "$out/retroarch"
readelf -W -h -A -l -d -V "$out/retroarch" > "$out/retroarch.elf.txt"
if grep -Eq '\((RUNPATH|RPATH)\)' "$out/retroarch.elf.txt"; then
  echo "Unexpected embedded library search path" >&2; exit 1
fi
python3 "$tools/retroarch_overlay.py" "$arch" "$out"
echo "RETROARCH_R23_BUILD=$out"
