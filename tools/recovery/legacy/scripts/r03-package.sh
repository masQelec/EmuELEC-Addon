#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r03-$1"
prefix="$out/prefix"
stage=$(mktemp -d "$out/hardware-XXXXXX")
mkdir -p "$stage/bin" "$stage/lib"
"$CC" --sysroot="$sysroot" -O2 -Wall -Wextra -Werror -I"$prefix/include/SDL2" \
  "$lab/tests/r03-hardware.c" -L"$prefix/lib" -Wl,-rpath-link,"$sysroot/usr/lib" \
  -lSDL2 -lEGL -lGLESv2 -o "$stage/bin/r03-hardware"
cp -P "$prefix/lib/"libSDL2-2.0.so.0* "$stage/lib/"
cp "$lab/tests/r03-hardware.sh" "$stage/run.sh"
chmod +x "$stage/run.sh"
tar -xOf "$lab/sources/SDL2-2.32.10.tar.gz" SDL2-2.32.10/LICENSE.txt > "$stage/SDL2-LICENSE.txt"
readelf -h -A -l -d -V "$stage/bin/r03-hardware" > "$out/probe.elf.txt"
(cd "$stage" && find bin lib -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$stage" -cf - . |
  gzip -n > "$out/r03-hardware-$1.tar.gz"
sha256sum "$out/r03-hardware-$1.tar.gz"
