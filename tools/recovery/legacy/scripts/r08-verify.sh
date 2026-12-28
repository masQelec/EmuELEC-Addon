#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
target=${1:?ng o ne}
root="build/r08-$target/package"
(cd "$root" && sha256sum -c SHA256SUMS)
zip="releases/script.masqelec.retro.prototype-0.0.1-$target.zip"
unzip -tq "$zip"
dest=$(mktemp -d "build/r08-$target/zip-check-XXXXXX")
unzip -q "$zip" -d "$dest"
(cd "$dest/script.masqelec.retro.prototype" && sha256sum -c SHA256SUMS)
archive="releases/emuelec-kodielec-experimental-$target.tar.gz"
dest=$(mktemp -d "build/r08-$target/tar-check-XXXXXX")
tar -xzf "$archive" -C "$dest"
(cd "$dest" && sha256sum -c SHA256SUMS)
[[ -z $(find "$root/lib" \( -iname 'libMali*' -o -iname 'libEGL*' -o -iname 'libGLES*' \) -print) ]]
while IFS= read -r -d '' binary; do
    if strings "$binary" | awk '/\/home\/ubuntu\/GitHub\/(emuelec-lab|KodiELEC)/{seen=1} END{exit !seen}'; then
        printf 'Referencia absoluta en %s\n' "$binary"
        exit 1
    fi
done < <(find "$root"/{bin,lib,cores} -type f \( -name '*.so*' -o -perm /111 \) -print0)
echo "$target archivos, hashes, bibliotecas y rutas PASS"
