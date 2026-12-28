#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r03-$1"
archive="$out/r03-hardware-$1.tar.gz"
case "$1" in
  ng) machine=ARM; klass=ELF32; loader=ld-linux-armhf.so.3 ;;
  ne) machine=AArch64; klass=ELF64; loader=ld-linux-aarch64.so.1 ;;
esac
sha256sum "$archive"
tar -tzf "$archive"
stage=$(mktemp -d "$out/check-XXXXXX")
tar -xzf "$archive" -C "$stage"
(cd "$stage" && sha256sum -c SHA256SUMS)
for binary in "$stage/bin/r03-hardware" "$stage/lib/libSDL2-2.0.so.0"; do
  file -L "$binary"
  readelf -h "$binary" | awk -v machine="$machine" -v klass="$klass" '
    $1=="Class:" {c=($2==klass)} $1=="Machine:" {m=($2==machine)} END{exit !(c&&m)}'
  dynamic=$(readelf -d "$binary")
  echo "$dynamic"
  [[ $dynamic != *RPATH* && $dynamic != *RUNPATH* ]]
  if [[ $1 == ng ]]; then
    readelf -A "$binary" | awk '/Tag_ABI_VFP_args: VFP registers/{ok=1} END{exit !ok}'
  fi
done
readelf -l "$stage/bin/r03-hardware" |
  awk -v loader="$loader" 'index($0,"/lib/"loader"]"){ok=1} END{exit !ok}'
[[ $(find "$stage/lib" -type f | wc -l) == 1 ]]
printf '%s PASS\n' "$1"
