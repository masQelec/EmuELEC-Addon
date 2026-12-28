#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:-releases}")
mkdir -p "$dest" build/r09-a2b
(cd releases && sha256sum -c SHA256SUMS.r08b)
for target in ng ne; do
    stage=$(mktemp -d build/r09-a2b/"$target"-XXXXXX)
    unzip -q "releases/script.masqelec.retro.prototype-0.0.2-$target.zip" -d "$stage"
    root="$stage/script.masqelec.retro.prototype"
    (cd "$root" && sha256sum -c SHA256SUMS)
    install -m755 runtime/prototype/{supervisor.py,frontend.sh,retro-kodi-launch} "$root/runtime/"
    install -Dm644 "build/r13-addon/r13/path_trust.py" "$root/runtime/r13/path_trust.py"
    install -m644 runtime/prototype/{addon.xml,README.txt} "$root/"
    (cd "$root" && find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
    python3 scripts/r08-kodi-zip.py "$root" "$dest/script.masqelec.retro.prototype-0.0.3-$target.zip"
done
(cd "$dest" && sha256sum script.masqelec.retro.prototype-0.0.3-{ng,ne}.zip > SHA256SUMS.r09-a2b)
