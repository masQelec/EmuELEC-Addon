#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
source scripts/cross-env.sh ng
umask 022
sec=$(cat build/r09-a2c-ng/source.path)
stage=build/r09-a5e/stage
mkdir -p "$stage"/{lib,runtime}
install -m644 scripts/r09-a5d-trace.py "$stage/trace.py"
install -m644 scripts/r09-a5e-matrix.py "$stage/matrix.py"
install -m644 build/r09-a5b/gate-data/gate-006.py "$stage/activity_gate.py"
install -m644 build/r09-a2c-ng/lib/libseccomp.so.2 "$stage/lib/"
python3 - <<'PY'
from pathlib import Path
out=Path("build/r09-a5e")
source=Path("runtime/security/seccomp-launch.c").read_text()
line="            bool display = has_fb && number == fb.st_rdev;"
assert source.count(line)==1
(out/"seccomp-launch.c").write_text(source.replace(line,line+"\n            display |= major_no == 29 && minor_no >= 1 && minor_no <= 3;"))
runner=Path("scripts/r09-a5d-run.py").read_text()
runner=runner.replace("import activity_gate", "import activity_gate\nfrom matrix import matrix")
start=runner.index("        if self.test", runner.index("    def wait_frontend"))
end=runner.index("\n\ndef main",start)
runner=runner[:start]+"        matrix(self, STAGE)\n"+runner[end:]
runner=runner.replace('    duration = 550 if test == "frontend" else 180','    duration = 360').replace('{"trace", "perf", "frontend"}','{"trace"}')
(out/"stage/run.py").write_text(runner)
PY
chmod 644 "$stage/run.py"
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -fPIE -pie -I build/r09-a5e -I "$sec/stage/usr/include" \
    tests/r09-a5e-egl.c -L "$sec/stage/usr/lib" -Wl,-z,relro,-z,now,-z,noexecstack,--enable-new-dtags,-rpath,'$ORIGIN/../lib' \
    -lseccomp -ldl -o "$stage/runtime/egl-matrix"
"$sdk/bin/$tuple-strip" --strip-debug "$stage/runtime/egl-matrix"
chmod 755 "$stage/runtime/egl-matrix"
(cd "$stage" && sha256sum activity_gate.py lib/libseccomp.so.2 matrix.py run.py runtime/egl-matrix trace.py > SHA256SUMS &&
    tar --sort=name --mtime=@0 --owner=0 --group=0 -cf ../matrix-ng.tar SHA256SUMS activity_gate.py lib/libseccomp.so.2 matrix.py run.py runtime/egl-matrix trace.py)
sha256sum build/r09-a5e/matrix-ng.tar
