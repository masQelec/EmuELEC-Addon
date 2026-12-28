#!/usr/bin/env bash
# Build the temporary tracer target with only an optional NG fb1–3 verifier delta.
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
source scripts/cross-env.sh ng
sec=$(cat build/r09-a2c-ng/source.path)
stage="$lab/build/r09-a5c/payload"
mkdir -p "$stage"/{runtime,lib}
install -m644 scripts/r09-a5c-trace.py "$stage/trace.py"
install -m644 build/r09-a2c-ng/lib/libseccomp.so.2 "$stage/lib/"
python3 - <<'PY'
from pathlib import Path
p=Path("runtime/security/seccomp-launch.c")
s=p.read_text()
line="            bool display = has_fb && number == fb.st_rdev;"
assert s.count(line)==1
Path("build/r09-a5c/seccomp-launch.c").write_text(s.replace(line, line+'''
#ifdef R09_A5C_NG_FB_AUDIT
            /* The B trial is allowed to see the three specific extra nodes;
             * the observer still checks the exact effective cgroup entries. */
            display |= major_no == 29 && minor_no >= 1 && minor_no <= 3;
#endif
'''))
PY
for profile in a b; do
    flags=()
    if [[ $profile == b ]]; then flags=(-DR09_A5C_NG_FB_AUDIT); fi
    "$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIE -pie "${flags[@]}"       -I build/r09-a5c -I "$sec/stage/usr/include" -I build/r03-ng/prefix/include/SDL2       tests/r09-a5c-egl.c -L "$sec/stage/usr/lib" -Wl,-z,relro,-z,now,-z,noexecstack,--enable-new-dtags,-rpath,'$ORIGIN/../lib'       -lseccomp -ldl -o "$stage/runtime/egl-diagnostic-$profile"
    "$sdk/bin/$tuple-strip" --strip-debug "$stage/runtime/egl-diagnostic-$profile"
done
find "$stage" -type d -exec chmod 0755 {} +
(cd "$stage" && sha256sum trace.py runtime/egl-diagnostic-{a,b} lib/libseccomp.so.2 > SHA256SUMS)
chmod 644 "$stage/SHA256SUMS"
tar --sort=name --mtime=@0 --owner=0 --group=0 -cf build/r09-a5c/comparison.tar -C "$stage"    SHA256SUMS trace.py lib/libseccomp.so.2 runtime/egl-diagnostic-a runtime/egl-diagnostic-b
sha256sum build/r09-a5c/comparison.tar
