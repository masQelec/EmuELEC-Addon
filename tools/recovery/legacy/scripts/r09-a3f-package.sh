#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:-releases}")
mkdir -p "$dest" build/r09-a3f
(cd releases && sha256sum -c SHA256SUMS.r08b && sha256sum -c SHA256SUMS.r09-a2b && sha256sum -c SHA256SUMS.r09-a2c)
for target in ng ne; do
    stage=$(mktemp -d build/r09-a3f/"$target"-XXXXXX)
    unzip -q "releases/script.masqelec.retro.prototype-0.0.4-$target.zip" -d "$stage"
    root="$stage/script.masqelec.retro.prototype"
    (cd "$root" && sha256sum -c SHA256SUMS)
    install -m755 "build/r09-a2c-$target/runtime/seccomp-launch" "$root/runtime/"
    install -m755 runtime/prototype/{frontend.sh,supervisor.py} "$root/runtime/"
    install -Dm644 "build/r13-addon/r13/path_trust.py" "$root/runtime/r13/path_trust.py"
    install -m644 runtime/prototype/{addon.xml,README.txt} "$root/"
    install -m644 runtime/prototype/storage-setup.py "$root/runtime/"
    install -m644 runtime/prototype/recovery/{masqelec-retro-storage.service,var-lib-private-masqelec_retro.mount} "$root/recovery/"
    (cd "$root" && find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
    python3 scripts/r08-kodi-zip.py "$root" "$dest/script.masqelec.retro.prototype-0.0.5-$target.zip"
done
(cd "$dest" && sha256sum script.masqelec.retro.prototype-0.0.5-{ng,ne}.zip > SHA256SUMS.r09-a3f)
