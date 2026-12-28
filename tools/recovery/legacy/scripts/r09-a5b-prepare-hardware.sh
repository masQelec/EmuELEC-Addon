#!/usr/bin/env bash
# Build the staging archive without contacting any decoder.
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
target=${1:-ng}
[[ $target == ng ]] # R09-A5 is authorized separately per device; NG first.
source scripts/cross-env.sh "$target"
(cd releases && sha256sum -c SHA256SUMS.r09-a3f)
stage=$(mktemp -d build/r09-a5b/hardware-ng-XXXXXX)
mkdir -p "$stage"/{runtime,lib,sdl-original}
install -m644 scripts/r09-a5b-run-graphics.py "$stage/run.py"
install -m644 scripts/r09-a5-gate.py "$stage/activity_gate.py"
install -m644 build/r03-ng/r03-hardware-ng.tar.gz "$stage/graphics.tar.gz"
unzip -p releases/script.masqelec.retro.prototype-0.0.5-ng.zip     script.masqelec.retro.prototype/lib/libSDL2-2.0.so.0 > "$stage/sdl-original/libSDL2-2.0.so.0"
unzip -p releases/script.masqelec.retro.prototype-0.0.5-ng.zip     script.masqelec.retro.prototype/lib/libseccomp.so.2 > "$stage/lib/libseccomp.so.2"
sec=$(cat build/r09-a2c-ng/source.path)
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIE -pie -I runtime/security -I "$sec/stage/usr/include"     tests/r09-a5b-graphics-launch.c -L "$sec/stage/usr/lib"     -Wl,-z,relro,-z,now,-z,noexecstack,--enable-new-dtags,-rpath,'$ORIGIN/../lib'     -lseccomp -o "$stage/runtime/graphics-launch"
"$sdk/bin/$tuple-strip" --strip-debug "$stage/runtime/graphics-launch"
find "$stage" -type d -exec chmod 0755 {} +
find "$stage" -type f -exec chmod 0644 {} +
chmod 0755 "$stage/runtime/graphics-launch"
(cd "$stage" && find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
tar --sort=name --format=gnu --mtime=@0 --owner=0 --group=0 --numeric-owner     -C "$stage" -cf - . | gzip -n > build/r09-a5b/graphics-comparison-ng.tar.gz
sha256sum build/r09-a5b/graphics-comparison-ng.tar.gz
