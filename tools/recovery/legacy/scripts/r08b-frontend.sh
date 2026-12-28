#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
case "${1:-}" in ng|ne) ;; *) exit 2 ;; esac
src=$(cat "build/r04-$1/source.path")
patchfile=audit/r08b/frontend-commands.patch
# Ensure the R07-B patch has already been applied.
patch --dry-run -R --forward --batch --fuzz=0 -p1 -d "$src" < audit/r07b/kodielec-mode.patch >/dev/null
if ! patch --dry-run -R --forward --batch --fuzz=0 -p1 -d "$src" < "$patchfile" >/dev/null 2>&1; then
    patch --forward --batch --fuzz=0 -p1 -d "$src" < "$patchfile"
fi
lab=$PWD
source scripts/cross-env.sh "$1"
cmake --build "$src/build" --target emulationstation --parallel "$jobs"
mkdir -p "build/r08b-$1/bin"
install -m 755 "$src/emulationstation" "build/r08b-$1/bin/"
"$sdk/bin/$tuple-strip" --strip-debug "build/r08b-$1/bin/emulationstation"
readelf -h -A -l -d -V "build/r08b-$1/bin/emulationstation" > "build/r08b-$1/emulationstation.elf.txt"
