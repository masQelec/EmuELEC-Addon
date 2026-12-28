#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
(cd releases && sha256sum -c SHA256SUMS)
for target in ng ne; do
    dest="build/r08b-$target"
    mkdir -p "$dest"
    root=$(mktemp -d "$dest/package-XXXXXX")
    tar -xf "releases/emuelec-kodielec-experimental-$target.tar.gz" -C "$root"
    (cd "$root" && sha256sum -c SHA256SUMS)
    install -m755 "$dest/bin/emulationstation" "$root/bin/"
    install -m755 runtime/prototype/{supervisor.py,frontend.sh} "$root/runtime/"
    install -Dm644 "build/r13-addon/r13/path_trust.py" "$root/runtime/r13/path_trust.py"
    install -m644 runtime/prototype/{addon.xml,README.txt} "$root/"
    mkdir -p "$root/recovery"
    install -m644 runtime/prototype/recovery/* "$root/recovery/"
    find "$root" -type f ! -perm /111 -exec chmod 0644 {} +
    find "$root" -type f -perm /111 -exec chmod 0755 {} +
    (cd "$root" && find . \( -type f -o -type l \) ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
    printf '%s\n' "$root" > "$dest/source.path"
    python3 scripts/r08-kodi-zip.py "$root" "releases/script.masqelec.retro.prototype-0.0.2-$target.zip"
done
(cd releases && sha256sum script.masqelec.retro.prototype-0.0.2-{ng,ne}.zip > SHA256SUMS.r08b)
