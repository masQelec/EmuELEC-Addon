#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r04-$1"
prefix="$out/prefix"
sdl="$lab/build/r03-$1/prefix"
mkdir -p "$out/tmp"
export TMPDIR="$out/tmp"
commit=3de652c69481de5fad2178ceebb9470950b3e683
src=$(mktemp -d "$out/emulationstation-XXXXXX")
git -C "$lab/../emuelec-emulationstation" archive "$commit" | tar -xf - -C "$src"
pugi=$(git -C "$lab/../emuelec-emulationstation" rev-parse "$commit:external/pugixml")
archive="pugixml-$pugi.tar.gz"
(cd "$lab/sources" && awk -v file="$archive" '$2==file' SHA256SUMS | sha256sum -c -)
tar -xf "$lab/sources/$archive" --strip-components=1 -C "$src/external/pugixml"

# The pkg-config metadata in the private VLC prefix already uses absolute paths.
export R04_PREFIX="$prefix"
cat > "$src/pkg-config" <<'WRAPPER'
#!/usr/bin/env bash
for argument in "$@"; do
  if [[ $argument == libvlc* ]]; then
    export PKG_CONFIG_SYSROOT_DIR= PKG_CONFIG_LIBDIR="$R04_PREFIX/lib/pkgconfig"
    break
  fi
done
exec /usr/bin/pkg-config "$@"
WRAPPER
chmod +x "$src/pkg-config"
cmake -S "$src" -B "$src/build" -G Ninja "${cross[@]}" \
  "-DCMAKE_FIND_ROOT_PATH=$sysroot;$prefix;$sdl" "-DCMAKE_PREFIX_PATH=$prefix;$sdl" \
  "-DCMAKE_EXE_LINKER_FLAGS=-Wl,-rpath-link,$prefix/lib -Wl,-rpath-link,$sysroot/usr/lib" \
  "-DPKG_CONFIG_EXECUTABLE=$src/pkg-config" \
  "-DSDL2_INCLUDE_DIR=$sdl/include/SDL2" "-DSDL2_LIBRARY_TEMP=$sdl/lib/libSDL2.so" \
  -DSDL2_BUILDING_LIBRARY=ON -DCMAKE_BUILD_TYPE=Release -DCMAKE_SKIP_RPATH=ON \
  -DGLES2=ON -DENABLE_EMUELEC=1 -DDISABLE_KODI=ON \
  -DENABLE_TTS=OFF -DCEC=OFF
cmake --build "$src/build" --target emulationstation --parallel "$jobs"
mkdir -p "$prefix/bin"
install -m 755 "$src/emulationstation" "$prefix/bin/emulationstation"
readelf -h -A -l -d -V "$prefix/bin/emulationstation" > "$out/emulationstation.elf.txt"
printf '%s\n' "$src" > "$out/source.path"
