"""Populate a disposable, offline ext4 guest from the host's runtime files."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

lab = Path(__file__).resolve().parents[1]
addon = lab.parent
root = Path(sys.argv[1])
for path in ("etc/systemd/system", "usr/bin", "usr/sbin", "usr/lib/systemd/system", "usr/lib64",
             "usr/lib/python3.14", "dev", "proc", "sys", "run", "tmp", "var/lib", "storage"):
    (root / path).mkdir(parents=True, exist_ok=True)
for path, target in {"bin": "usr/bin", "sbin": "usr/sbin", "lib": "usr/lib", "lib64": "usr/lib64",
                     "etc/systemd/system/default.target": "fix4.target"}.items():
    item = root / path
    if not item.is_symlink():
        item.symlink_to(target)
for path in ("login.defs", "os-release", "nsswitch.conf"):
    shutil.copyfile("/etc/" + path, root / "etc" / path)
(root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\nnobody:x:65534:65534:nobody:/:/bin/false\n")
(root / "etc/group").write_text("root:x:0:\nnogroup:x:65534:\n")
(root / "etc/machine-id").touch()
(root / "etc/hostname").write_text("fix4-lab\n")
vm_source = os.environ.get("R18_VM_SOURCE", "LOCAL USB LOCAL")
if vm_source not in {"LOCAL", "USB", "LOCAL USB LOCAL"}:
    raise ValueError("Invalid source selection for the VM")
(root / "etc/r18-lab-sources").write_text(vm_source + "\n")
installed = set()


def copy(path, libraries=True):
    path = Path(path)
    if path in installed:
        return
    installed.add(path)
    dst = root / str(path).lstrip("/")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dst)
    if libraries:
        for line in subprocess.run(["ldd", str(path)], capture_output=True, text=True).stdout.splitlines():
            match = re.search(r"(/\S+) \(", line)
            if match:
                copy(match[1])


for cmd in ("dash", "systemctl", "systemd-run", "mount", "grep", "dirname", "head", "cut",
            "mkdir", "cat", "rm", "sha256sum", "readlink", "ls", "stat", "python3.14", "sleep", "id", "wc", "chmod"):
    copy("/usr/bin/" + cmd)
for name in ("systemd", "systemd-executor", "systemd-journald", "systemd-shutdown"):
    copy("/usr/lib/systemd/" + name)
for path in Path("/usr/lib/systemd/system").glob("systemd-journald*"):
    if path.is_file():
        shutil.copyfile(path, root / "usr/lib/systemd/system" / path.name)
lib = Path("/usr/lib/python3.14")
shutil.copytree(lib, root / "usr/lib/python3.14", dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", "test", "tests", "ensurepip"))
for extension in lib.glob("lib-dynload/*.so"):
    copy(extension)
for path, target in {"usr/bin/sh": "dash", "usr/bin/python3": "python3.14"}.items():
    item = root / path
    if not item.is_symlink():
        item.symlink_to(target)

package = root / "storage/.kodi/addons/script.masqelec.retro.prototype"
runtime = package / "runtime"
for parent in (runtime, package / "bin", package / "lib", package / "cores", package / "config",
               root / "storage/.masqelec-retro/data/.r15", root / "storage/local/nes", root / "storage/usb/nes"):
    parent.mkdir(parents=True, exist_ok=True)
for part in ("r13", "r14", "r15", "r16"):
    shutil.copytree(addon / part, runtime / part, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy2(addon / "r15/frontend.sh", runtime / "frontend.sh")
shutil.copy2(lab / "runtime/supervisor.py", runtime / "supervisor.py")
rom = Path(os.environ["R18_FIXTURE_NES"])
shutil.copyfile(rom, root / "storage/local/nes/local.nes")
shutil.copyfile(root / "storage/local/nes/local.nes", root / "storage/usb/nes/usb.nes")
settings = {"local_root": "/storage/local", "usb_uuids": ["R18-KINGSTON"], "usb_rom_root": "usb"}
(root / "storage/.masqelec-retro/data/.r15/sources.json").write_text(json.dumps(settings))
c = (lab / "runtime/seccomp-launch.c").read_text()
# Use real seccomp, environment closure, uid guard, mount guards and exec.
# The VM has cgroup v2 and no KodiELEC input/graphics devices.
c = c.replace("return cap > 0 && device_policy();", "return cap > 0;")
src = root.parent / "vm-launcher.c"
src.write_text(c)
seccomp = Path(os.environ["R18_SECCOMP_PREFIX"])
shutil.copyfile(os.environ["R18_LIBSECCOMP"], package / "lib/libseccomp.so.2")
subprocess.run(["gcc", "-O2", "-I", str(seccomp / "include"), str(src),
                "-L", str(seccomp / "lib"), "-Wl,-rpath,$ORIGIN/../lib", "-lseccomp",
                "-o", str(runtime / "seccomp-launch")], check=True)
(runtime / "seccomp-launch").chmod(0o755)

# Guest simulates only engine presentation and the observed USB transport.
dispatch = runtime / "r15/dispatch.py"
data = dispatch.read_text()
needle = 'if __name__ == "__main__":\n    try:'
assert needle in data
dispatch.write_text(data.replace(needle, '''ABI["Amlogic-ng.arm"] = (2, 62)
from r13.storage import Mount
USB_PROTECTION = Path("/run/credentials/r18-fix4-USB.service/usb-system-disks")
observed_mounts = lambda: [Mount("/dev/r18", Path("/storage"), "ext4", False)]
def observed_block_devices(*, protection, **kwargs):
    if protection != {"fixture": True}:
        raise ValueError("Missing authenticated device fixture")
    return [{"type":"part", "tran":"usb", "path":"/dev/r18", "uuid":"R18-KINGSTON"}]
''' + needle))
src = root.parent / "engine.c"
src.write_text(r'''
#include <stdio.h>
#include <string.h>
int main(int argc, char **argv) {
    FILE *rom = fopen(argv[argc-1], "rb");
    if (!rom || fgetc(rom) != 'N') return 4;
    fclose(rom);
    for (int i=1; i+1<argc; i++) {
        if (strcmp(argv[i], "--save")) continue;
        FILE *previous = fopen(argv[i+1], "r");
        if (previous) {
            if (fgetc(previous) != 'R') return 9;
            fclose(previous);
            printf("SAVE_REOPENED %s\n", argv[i+1]);
        }
        FILE *save = fopen(argv[i+1], "w");
        if (!save) return 7;
        fputs("R18-FIX4", save);
        fclose(save);
        printf("ENGINE_ROM_READ %s\nSAVE_WRITTEN %s\n", argv[argc-1], argv[i+1]);
        return 0;
    }
    return 5;
}
''')
subprocess.run(["gcc", str(src), "-o", str(package / "bin/retroarch")], check=True)
shutil.copy2(package / "bin/retroarch", package / "cores/fceumm_libretro.so")
(package / "config/nes.cfg").touch()
(package / "bin/retroarch").chmod(0o755)
(package / "cores/fceumm_libretro.so").chmod(0o644)
(package / "config/nes.cfg").chmod(0o644)
(package / "platform.txt").write_text("Amlogic-ng.arm")
files = ("bin/retroarch", "cores/fceumm_libretro.so", "config/nes.cfg")
(package / "r15-engines.json").write_text(json.dumps({"platform":"Amlogic-ng.arm",
    "sha256": {p: hashlib.sha256((package/p).read_bytes()).hexdigest() for p in files}}))
es = package / "bin/emulationstation"
es.write_text('''#!/bin/sh
set -eu
if [ -n "${MASQELEC_R15_RESUME:-}" ]; then printf 'ES_RETURN %s\\n' "$MASQELEC_R15_SOURCE"; exit 0; fi
printf 'ES_CATALOG %s\\n' "$MASQELEC_R15_SOURCE"
cat "$MASQELEC_R15_CATALOG"/nes/gamelist.xml
for marker in "$MASQELEC_R15_CATALOG"/nes/*.r15; do
    token=${marker##*/}
    (umask 077; printf '%s\\n' "${token%.r15}" > "$MASQELEC_PILOT_HANDOFF")
done
''')
es.chmod(0o755)
shutil.copy2(Path(__file__).with_name("guest.sh"), root / "guest.sh")
(root / "etc/systemd/system/fix4.service").write_text(
    "[Unit]\nDescription=R18-FIX4 offline lab\nDefaultDependencies=no\nAfter=systemd-journald.socket\n"
    "[Service]\nType=oneshot\nExecStart=/bin/sh /guest.sh\nStandardOutput=tty\nStandardError=tty\nTTYPath=/dev/ttyS0\n")
(root / "etc/systemd/system/fix4.target").write_text(
    "[Unit]\nDescription=R18-FIX4 lab target\nDefaultDependencies=no\nWants=fix4.service\n")
