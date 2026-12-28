#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
src=${2:-$(cat "$lab/build/r04-$1/source.path")}
src=$(realpath "$src")
[[ $src == "$lab/build/r04-$1"/emulationstation-* ]]
out="$lab/build/r07b-$1"
mkdir -p "$out/bin"
patchfile="$lab/audit/r07b/kodielec-mode.patch"
if patch --dry-run -R --forward --batch --fuzz=0 -p1 -d "$src" < "$patchfile" >/dev/null 2>&1; then
    echo "Parche KodiELEC ya aplicado"
else
    patch --forward --fuzz=0 -p1 -d "$src" < "$patchfile"
fi
cmake --build "$src/build" --target emulationstation --parallel "$jobs"
install -m 755 "$src/emulationstation" "$out/bin/emulationstation"
readelf -h -A -l -d -V "$out/bin/emulationstation" > "$out/emulationstation.elf.txt"
cp -a "$src/resources" "$out/"
install -m 644 "$src/LICENSE.md" "$out/LICENSE.md"
