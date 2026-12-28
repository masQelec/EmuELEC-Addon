#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:-releases}")
mkdir -p "$dest" build/r09-a2c
(cd releases && sha256sum -c SHA256SUMS.r08b && sha256sum -c SHA256SUMS.r09-a2b)
for target in ng ne; do
    stage=$(mktemp -d build/r09-a2c/"$target"-XXXXXX)
    unzip -q "releases/script.masqelec.retro.prototype-0.0.3-$target.zip" -d "$stage"
    root="$stage/script.masqelec.retro.prototype"
    (cd "$root" && sha256sum -c SHA256SUMS)
    native="build/r09-a2c-$target"
    install -m755 "$native/runtime/seccomp-launch" "$root/runtime/"
    install -m644 "$native/lib/libseccomp.so.2" "$root/lib/"
    install -m644 "$native/licenses/libseccomp-COPYING" "$root/licenses/"
    install -m755 runtime/prototype/supervisor.py "$root/runtime/"
    install -Dm644 "build/r13-addon/r13/path_trust.py" "$root/runtime/r13/path_trust.py"
    install -m644 runtime/prototype/{addon.xml,README.txt} "$root/"
    (cd "$root" && find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
    python3 scripts/r08-kodi-zip.py "$root" "$dest/script.masqelec.retro.prototype-0.0.4-$target.zip"
    probe="$stage/seccomp-probe-$target"
    mkdir -p "$probe"/{runtime,lib,licenses}
    install -m755 "$native/runtime/seccomp-launch" "$probe/runtime/"
    install -m644 "$native/lib/libseccomp.so.2" "$probe/lib/"
    install -m644 "$native/licenses/libseccomp-COPYING" "$probe/licenses/"
    install -m644 runtime/security/PROBE.txt "$probe/README.txt"
    (cd "$probe" && find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
    tar --sort=name --format=gnu --mtime=@0 --owner=0 --group=0 --numeric-owner \
        -C "$stage" -cf - "seccomp-probe-$target" | gzip -n > "$dest/seccomp-probe-$target.tar.gz"
done
(cd "$dest" && sha256sum script.masqelec.retro.prototype-0.0.4-{ng,ne}.zip seccomp-probe-{ng,ne}.tar.gz > SHA256SUMS.r09-a2c)
