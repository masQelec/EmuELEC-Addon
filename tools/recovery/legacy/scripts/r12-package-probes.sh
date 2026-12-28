#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
runtime=$(cat build/r12-runtime.path)
[[ $runtime == "$lab"/build/r12-runtime-* ]]
dest=build/r12-packages
mkdir -p "$dest"
work=$(mktemp -d "$dest/stage-XXXXXX")
mkdir "$work/bin" "$work/lib" "$work/licenses"
install -m755 "$runtime"/bin/{abi-static,hello-dynamic,seccomp-probe} "$work/bin/"
install -m755 "$runtime"/lib/{ld-linux-aarch64.so.1,libc.so.6} "$work/lib/"
glibc=$(cat build/r12-glibc.path)
[[ $glibc == "$lab"/build/r12-glibc-* ]]
install -m644 "$glibc/source"/{COPYING,COPYING.LIB} "$work/licenses/"
install -m644 build/r09-a2c-ne/licenses/libseccomp-COPYING "$work/licenses/"
(
    cd "$work"
    find bin lib licenses -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
    tar --sort=name --mtime=@0 --owner=0 --group=0 -cf ../r12-open-probes-ng-aarch64.tar \
        SHA256SUMS bin lib licenses
)
sha256sum "$dest/r12-open-probes-ng-aarch64.tar"
