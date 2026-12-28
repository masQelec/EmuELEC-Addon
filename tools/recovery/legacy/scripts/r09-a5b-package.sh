#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:-releases}")
mkdir -p "$dest" build/r09-a5b
(cd releases && sha256sum -c SHA256SUMS.r09-a3f)
for target in ng ne; do
    stage=$(mktemp -d build/r09-a5b/"$target"-XXXXXX)
    unzip -q "releases/script.masqelec.retro.prototype-0.0.5-$target.zip" -d "$stage"
    root="$stage/script.masqelec.retro.prototype"
    (cd "$root" && sha256sum -c SHA256SUMS)
    lib="libSDL2-2.0.so.0.3200.10"
    lab=$PWD
    source scripts/cross-env.sh "$target"
    "$sdk/bin/$tuple-strip" --strip-debug -o "$root/lib/$lib" "build/r09-a5b-sdl-$target/prefix/lib/$lib"
    chmod --reference="$root/lib/libSDL2-2.0.so.0" "$root/lib/$lib"
    cp "$root/lib/$lib" "$root/lib/libSDL2-2.0.so.0"
    install -m755 runtime/prototype/frontend.sh "$root/runtime/"
    install -m644 runtime/prototype/{addon.xml,README.txt} "$root/"
    install -m644 runtime/prototype/config/nes.cfg "$root/config/"
    (cd "$root" && find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
    python3 scripts/r08-kodi-zip.py "$root" "$dest/script.masqelec.retro.prototype-0.0.6-$target.zip"
done
(cd "$dest" && sha256sum script.masqelec.retro.prototype-0.0.6-{ng,ne}.zip > SHA256SUMS.r09-a5b)
