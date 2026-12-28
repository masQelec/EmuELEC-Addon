"""Add the narrow AV fixture allowlist binary to the temporary NG payload."""
from pathlib import Path
import shutil
import subprocess

base = Path("build/r09-a6")
source = base / "av-stage"
stage = base / "av-retry"
shutil.copytree(source, stage, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
runner = stage / "run.py"
text = runner.read_text()
needle = '("av.nes", "fixtures/masqelec-test.nes")'
assert text.count(needle) == 1
runner.write_text(text.replace(needle, needle + ', ("emulationstation", "bin/emulationstation")'))
target = stage / "runtime/emulationstation"
shutil.copyfile(base / "av-build/emulationstation", target)
target.chmod(0o755)
files = sorted(p for p in stage.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
paths = [str(p.relative_to(stage)) for p in files]
(stage / "SHA256SUMS").write_bytes(subprocess.check_output(["sha256sum", *paths], cwd=stage))
(stage / "SHA256SUMS").chmod(0o644)
subprocess.run(["tar", "--sort=name", "--mtime=@0", "--owner=0", "--group=0", "-cf",
                str((base / "av-retry-ng.tar").resolve()), "SHA256SUMS", *paths], cwd=stage, check=True)
