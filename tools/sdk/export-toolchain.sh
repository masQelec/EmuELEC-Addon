#!/bin/bash
# Optional large offline backup. Never modifies the original KodiELEC build.
set -euo pipefail
here=$(cd -- "$(/usr/bin/dirname -- "$0")" && pwd)
source "$here/env.sh"
target=${1:?ng or ne}
[[ "$target" == ng || "$target" == ne ]]
sdk_env "$target"
toolchain=$(realpath "$(dirname "$CC")/..")
commit=$(git -C "$KODIELEC_ROOT" rev-parse HEAD)
test -z "$(git -C "$KODIELEC_ROOT" status --porcelain --untracked-files=no)"
out=${2:?new output directory}
mkdir "$out"
out=$(realpath "$out")
# Split below release asset size limits; do not make a second giant tar on disk.
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner \
    -C "$(dirname "$toolchain")" -cf - "$(basename "$toolchain")" | gzip -n | \
    split -b 1000M -d -a 3 - "$out/toolchain-$target.tar.gz.part-"
{
  echo "target=$target"
  echo "kodielec_commit=$commit"
  echo "original_toolchain=$toolchain"
  echo "sysroot=$SDK_SYSROOT"
  "$CC" --version
  "$CC" -dumpmachine
  sha256sum "$CC"
} > "$out/provenance.txt"
(cd "$out" && sha256sum provenance.txt toolchain-*.part-* > SHA256SUMS)
echo "TOOLCHAIN_BACKUP=$out"
echo "RELOCATION_TEST=PENDING"
