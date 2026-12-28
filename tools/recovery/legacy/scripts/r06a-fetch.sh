#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
dest=references/r06a
mkdir -p "$dest"
fetch() {
    local url=$1 file=$2
    if [[ ! -s $file ]]; then
        curl -fsSL --connect-timeout 10 --max-time 120 "$url" -o "$file.part" || return
        mv "$file.part" "$file"
    fi
}
for spec in ng/arm ne/aarch64; do
    target=${spec%/*}
    base="https://addons.coreelec.org/Amlogic-$target/21.3/${spec#*/}"
    dir="$dest/$target"
    mkdir -p "$dir"
    fetch "$base/addons.xml.gz" "$dir/addons.xml.gz" || continue
    fetch "$base/addons.xml.gz?sha256" "$dir/addons.xml.gz.sha256" || continue
    python3 - "$dir" <<'PY' > "$dir/versions.tsv"
import gzip, hashlib, pathlib, re, sys, xml.etree.ElementTree as ET
root = pathlib.Path(sys.argv[1])
archive = root / 'addons.xml.gz'
expected = re.search(r'\b[a-fA-F0-9]{64}\b', (root/'addons.xml.gz.sha256').read_text())
if not expected or hashlib.sha256(archive.read_bytes()).hexdigest() != expected[0].lower():
    raise SystemExit('SHA256 del índice no coincide')
wanted = {'fceumm','snes9x','genplus','gambatte','mgba','gpsp','pcsx-rearmed','fbneo'}
for addon in ET.fromstring(gzip.decompress(archive.read_bytes())).findall('addon'):
    name, version = addon.get('id',''), addon.get('version','')
    if name.startswith('game.libretro.') and name.split('.')[-1] in wanted and re.fullmatch(r'[\w.+-]+', version):
        print(name, version, sep='\t')
PY
    while IFS=$'\t' read -r name version; do
        fetch "$base/$name/$name-$version.zip" "$dir/$name-$version.zip" || continue
    done < "$dir/versions.tsv"
done
fetch https://codeload.github.com/libretro/Lakka-LibreELEC/tar.gz/4f70542a559cd0f3eeb40726ac507279a75cc6b1 "$dest/lakka-4f70542a559cd0f3eeb40726ac507279a75cc6b1.tar.gz"
