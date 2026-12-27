#!/usr/bin/env bash
# Rebuild the experimental ARM64 driver from its published source, not a dirty tree.
set -euo pipefail
research=$(realpath "${1:?existing mali-panvk research directory}")
out=$(realpath -m "${2:?new output directory}")
tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source_commit=2f43c3a4bac4773242bd7ee6424bde26b2a1bfff
cross="$research/kodielec-aarch64.ini"
reference="$research/build-kodielec/meson-private/cmd_line.txt"
host="$research/build-host/bin"
validated="$research/vk05-probe/validated/vk16-loader"
baseline="$research/vk05-probe/vk18/d27c"

test ! -e "$out"
test -f "$cross"
test -f "$reference"
for name in mesa_clc vtn_bindgen2 panfrost_compile; do
    test -x "$host/$name"
done
test -f "$validated/libvulkan.so.1"
(cd "$baseline" && sha256sum -c SHA256SUMS-candidate)
# Pin the physically validated VK16 loader bytes, independent of manifest filename.
loader_sha=b038053e0e8ff5986a9479e1c456440358325cc07b44b5873a62fe661ac8579b
if ! awk -v sha="$loader_sha" '$1 == sha {found=1} END {exit !found}' "$validated/SHA256SUMS"; then
    echo "VK16 validated loader digest missing from manifest" >&2
    exit 1
fi
(cd "$validated" && printf '%s  libvulkan.so.1\n' "$loader_sha" | sha256sum -c -)

mkdir -p "$out"
git clone --depth 1 --branch kodielec --single-branch \
    https://github.com/masQelec/mali-panvk.git "$out/src"
if [[ $(git -C "$out/src" rev-parse HEAD) != "$source_commit" ]]; then
    git -C "$out/src" fetch --depth 1 origin "$source_commit"
fi
git -C "$out/src" checkout --detach "$source_commit"
test "$(git -C "$out/src" rev-parse HEAD)" = "$source_commit"
test -z "$(git -C "$out/src" status --porcelain)"
# Reuse download cache, not built objects, without modifying the original.
if [[ -d "$research/subprojects/packagecache" ]]; then
    mkdir -p "$out/src/subprojects/packagecache"
    cp -a --reflink=auto "$research/subprojects/packagecache/." "$out/src/subprojects/packagecache/"
fi
export PATH="$host:$PATH"
# Preserve the proven Meson option set (including any subproject options).
# perfetto is a boolean at the pinned commit, NOT a feature option.
python3 - "$reference" "$cross" "$out" <<'PY'
import configparser
import json
from pathlib import Path
import subprocess
import sys

reference, cross, out = map(Path, sys.argv[1:])
config = configparser.ConfigParser(interpolation=None, delimiters=("=",))
config.optionxform = str
with reference.open() as stream:
    config.read_file(stream)
options = dict(config["options"])
options.update({"perfetto": "false", "kodielec-fbdev": "true", "buildtype": "release"})
# Validate defaults as well as requested values after configuring.
command = ["meson", "setup", str(out / "build"), str(out / "src"),
           "--cross-file", str(cross)]
command.extend(f"-D{key}={value}" for key, value in sorted(options.items()))
(out / "configure-command.json").write_text(json.dumps(command, indent=2) + "\n")
subprocess.run(command, check=True)
result = json.loads(subprocess.check_output(
    ["meson", "introspect", "--buildoptions", str(out / "build")], text=True))
actual = {item["name"]: item["value"] for item in result}
required = {"vulkan-drivers": ["panfrost"], "gallium-drivers": [], "platforms": [],
            "llvm": "disabled", "kodielec-fbdev": True, "perfetto": False,
            "mesa-clc": "system", "precomp-compiler": "system", "buildtype": "release"}
for key, value in required.items():
    if actual.get(key) != value:
        raise ValueError(f"Unexpected build option {key}: {actual.get(key)!r}")
for key in ("c_args", "cpp_args"):
    if "-mno-outline-atomics" not in actual.get(key, []):
        raise ValueError(f"Missing legacy CPU argument in {key}")
(out / "build-options.json").write_text(json.dumps(result, indent=2) + "\n")
PY

ninja -C "$out/build" src/panfrost/vulkan/libvulkan_panfrost.so
mkdir "$out/provider"
install -m 0644 "$out/build/src/panfrost/vulkan/libvulkan_panfrost.so" \
    "$out/provider/libvulkan_panfrost.so"
install -m 0644 "$validated/libvulkan.so.1" "$out/provider/libvulkan.so.1"
driver_sha=$(sha256sum "$out/provider/libvulkan_panfrost.so" | cut -d' ' -f1)
python3 "$tools/vulkan_provider.py" "$out/provider" "$source_commit" "$driver_sha" "$loader_sha" \
    > "$out/provider/receipt.json"
(cd "$out/provider" && sha256sum libvulkan.so.1 libvulkan_panfrost.so receipt.json > SHA256SUMS)
for lib in libvulkan.so.1 libvulkan_panfrost.so; do
    readelf -W -h -d -V "$out/provider/$lib" > "$out/$lib.elf.txt"
done
# This receipt proves source/ABI/integrity only. It is not physical validation.
cat "$out/provider/receipt.json"
echo "VULKAN_PROVIDER=$out/provider"
echo "VULKAN_PROVIDER_BUILD=PASS"
