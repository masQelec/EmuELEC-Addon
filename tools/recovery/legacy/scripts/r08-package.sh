#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r08-$1"
root="$out/package"
mkdir -p "$root"/{bin,lib/vlc/plugins,cores,runtime,config,fixtures,licenses}
sdl="$lab/build/r05b-$1/sdl/prefix"
es="$lab/build/r04-$1/prefix"
vlc="$lab/build/r04-$1/vlc-portable-root/usr"
ra="$lab/build/r05b-$1/retroarch"
frontend="$lab/build/r07b-$1"
core="$lab/build/r06-$1/cores/fceumm_libretro.so"
patchelf="$lab/build/r05b-tools/patchelf-0.18.0/src/patchelf"
install -m 755 "$frontend/bin/emulationstation" "$ra/bin/retroarch" "$root/bin/"
install -m 755 "$core" "$root/cores/"
cp -a "$frontend/resources" "$root/bin/"
cp -P "$sdl/lib/"libSDL2-2.0.so.0* "$es/lib/"libSDL2_mixer-2.0.so.0* "$root/lib/"
cp -P "$es/lib/libfreeimage.so.3" "$es/lib/libfreeimage-3.18.0.so" "$root/lib/"
cp -P "$vlc/lib/"libvlc.so.5* "$vlc/lib/"libvlccore.so.9* "$root/lib/"
mapfile -t plugins < <(find "$vlc/lib/vlc/plugins" -mindepth 2 -type f -name '*.so' | sort)
[[ ${#plugins[@]} == 8 ]]
cp "${plugins[@]}" "$root/lib/vlc/plugins/"
install -m 755 "$lab/runtime/prototype/"{frontend.sh,retro-kodi-launch,supervisor.py} "$root/runtime/"
install -Dm644 "$lab/build/r13-addon/r13/path_trust.py" "$root/runtime/r13/path_trust.py"
install -m 644 "$lab/runtime/prototype/"{README.txt,addon.xml,default.py} "$root/"
printf 'Amlogic-%s\n' "$platform" > "$root/platform.txt"
install -m 644 "$lab/runtime/prototype/config/"*.cfg "$root/config/"
python3 "$lab/scripts/r08-fixture.py" "$root/fixtures/masqelec-test.nes"
"$CC" --sysroot="$sysroot" -O2 -Wall -Wextra -Werror -I"$ra/include" \
    "$lab/tests/r06-core-compare.c" -ldl -o "$root/bin/compare-libretro"
install -m644 "$sdl/share/licenses/SDL2/LICENSE.txt" "$root/licenses/SDL2.txt"
install -m644 "$es/share/licenses/SDL2_mixer/LICENSE.txt" "$root/licenses/SDL2_mixer.txt"
install -m644 "$frontend/LICENSE.md" "$root/licenses/EmulationStation.md"
tar -xOf "$lab/sources/"vlc-3.0.17.4.tar.xz vlc-3.0.17.4/COPYING > "$root/licenses/VLC.txt"
unzip -p "$lab/sources/FreeImage3180.zip" FreeImage/license-fi.txt > "$root/licenses/FreeImage.txt"
install -m644 "$ra/COPYING" "$root/licenses/COPYING"
archive=$(find "$lab/sources/cores" -name 'fceumm-*.tar.gz')
tar -tf "$archive" > "$out/fceumm-files.txt"
license=$(awk -F/ 'NF==2 && tolower($2) ~ /^(copying|license)/ {print; exit}' "$out/fceumm-files.txt")
if [[ -n $license ]]; then tar -xOf "$archive" "$license" > "$root/licenses/FCEUmm.txt"; fi
install -m644 "$lab/audit/r06/revisions.tsv" "$root/licenses/CORE-SOURCES.tsv"
while IFS= read -r -d '' item; do
    if [[ $(od -An -tx1 -N4 "$item" | tr -d ' \n') == 7f454c46 ]]; then
        "$sdk/bin/$tuple-strip" --strip-debug "$item"
        if [[ -n $("$patchelf" --print-rpath "$item") ]]; then "$patchelf" --remove-rpath "$item"; fi
    fi
done < <(find "$root"/{bin,lib,cores} -type f -print0)
(cd "$root" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
archive="$lab/releases/emuelec-kodielec-experimental-$1.tar.gz"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$root" -cf - . | gzip -n > "$archive"
sha256sum "$archive"
kodi="$lab/releases/script.masqelec.retro.prototype-0.0.1-$1.zip"
python3 "$lab/scripts/r08-kodi-zip.py" "$root" "$kodi"
sha256sum "$kodi"
