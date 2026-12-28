#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
name=${2:?Core}
row=$(awk -F '\t' -v name="$name" '$1==name' "$lab/audit/r06/revisions.tsv")
[[ -n $row ]]
IFS=$'\t' read -r name repo revision license <<< "$row"
archive="$name-$revision.tar.gz"
hash=$(cd "$lab/sources/cores" && awk -v file="$archive" '$2==file' SHA256SUMS)
[[ -n $hash ]]
(cd "$lab/sources/cores" && sha256sum -c - <<<"$hash")
out="$lab/build/r06-$1"
mkdir -p "$out/cores" "$out/manifests" "$out/work"
src=$(mktemp -d "$out/work/$name-XXXXXX")
tar -xf "$lab/sources/cores/$archive" --strip-components=1 -C "$src"
cd "$src"
export CFLAGS='-O2' CXXFLAGS='-O2'
args=(CC="$CC" CXX="$CXX" AR="$AR" RANLIB="$RANLIB")
case "$name" in
  fceumm|gambatte) args+=(-f Makefile.libretro platform=unix) ;;
  genesis-plus-gx)
    args+=(-f Makefile.libretro platform=unix)
    if [[ $1 == ng ]]; then export CFLAGS="$CFLAGS -DALIGN_LONG"; fi ;;
  snes9x)
    args+=(-C libretro platform=unix)
    if [[ $1 == ng ]]; then export CXXFLAGS="$CXXFLAGS -DARM"; fi ;;
  mgba)
    args+=(-f Makefile.libretro)
    if [[ $1 == ng ]]; then args+=(platform=unix-armv HAVE_NEON=1); else args+=(platform=unix); fi ;;
  gpsp)
    if [[ $1 == ng ]]; then args+=(platform=armv); else args+=(platform=arm64); fi ;;
  pcsx_rearmed)
    args+=(-f Makefile.libretro GIT_VERSION="$revision")
    export ALLOW_LIGHTREC_ON_ARM=1
    if [[ $1 == ng ]]; then args+=(platform=rpi4); else args+=(platform=CortexA73_G12B); fi ;;
  fbneo)
    sed -i 's/LDFLAGS += -static-libgcc -static-libstdc++/LDFLAGS += -static-libgcc/' src/burner/libretro/Makefile
    args+=(-C src/burner/libretro platform=unix USE_CYCLONE=0 profile=performance)
    if [[ $1 == ng ]]; then args+=(HAVE_NEON=1); fi ;;
esac
printf '%q ' make "${args[@]}"
printf '\n'
make -j"$jobs" "${args[@]}"
mapfile -t binaries < <(find . -type f -name '*libretro.so')
[[ ${#binaries[@]} == 1 ]]
binary="$out/cores/${binaries[0]##*/}"
install -m 755 "${binaries[0]}" "$binary"
{
  printf 'Core: %s\nRepositorio: %s\nRevision: %s\nLicencia en receta: %s\n' "$name" "$repo" "$revision" "$license"
  stat -c 'Bytes: %s' "$binary"
  sha256sum "$binary"
  file "$binary"
  readelf -h -A -l -d -V "$binary"
  nm -D --defined-only "$binary" | awk '$NF ~ /^retro_/'
  find . -maxdepth 2 -type f | sort | awk 'tolower($0) ~ /license|copying|licence/'
} > "$out/manifests/$name.txt"
python3 "$lab/scripts/libretro-exports.py" "$binary" "$1"
