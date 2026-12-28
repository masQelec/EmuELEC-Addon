"""Check 0.0.4 archive and native closure against the verified 0.0.3."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ADDON = "script.masqelec.retro.prototype"
PREFIX = ADDON + "/"
ADDED = {"lib/libseccomp.so.2", "runtime/seccomp-launch", "licenses/libseccomp-COPYING"}
CHANGED = {"SHA256SUMS", "runtime/supervisor.py", "addon.xml", "README.txt"}


def elf(blob):
    with TemporaryDirectory() as temp:
        path = Path(temp, "elf")
        path.write_bytes(blob)
        return subprocess.check_output(["readelf", "-W", "-h", "-A", "-l", "-d", "-V", "-s", str(path)],
                                       text=True, errors="replace")


for arch, bits, machine, interpreter in (
    ("ng", 32, "ARM", "/lib/ld-linux-armhf.so.3"),
    ("ne", 64, "AArch64", "/lib/ld-linux-aarch64.so.1"),
):
    new = Path(f"releases/{ADDON}-0.0.4-{arch}.zip").resolve()
    old = new.with_name(new.name.replace("0.0.4", "0.0.3"))
    with ZipFile(new) as candidate, ZipFile(old) as baseline:
        info = candidate.infolist()
        names = {item.filename for item in info}
        assert len(info) == len(names) and not candidate.testzip()
        assert names == set(baseline.namelist()) | {PREFIX + name for name in ADDED}
        for item in info:
            path = PurePosixPath(item.filename)
            assert path.parts[0] == ADDON and ".." not in path.parts
            mode = item.external_attr >> 16
            assert stat.S_ISREG(mode) and stat.S_IMODE(mode) in {0o644, 0o755}
            if item.filename in baseline.namelist():
                assert mode == baseline.getinfo(item.filename).external_attr >> 16
        assert {name.removeprefix(PREFIX) for name in baseline.namelist()
                if candidate.read(name) != baseline.read(name)} == CHANGED
        addon = ET.fromstring(candidate.read(PREFIX + "addon.xml"))
        assert addon.attrib["id"] == ADDON and addon.attrib["version"] == "0.0.4"
        assert [node.attrib["point"] for node in addon.findall("extension")] == [
            "xbmc.python.script", "xbmc.addon.metadata"]
        verified = set()
        for line in candidate.read(PREFIX + "SHA256SUMS").decode().splitlines():
            digest, file = line.split(maxsplit=1)
            key = PREFIX + file.removeprefix("./")
            assert key not in verified and sha256(candidate.read(key)).hexdigest() == digest
            verified.add(key)
        assert verified == names - {PREFIX + "SHA256SUMS"}
        for label in ("runtime/seccomp-launch", "lib/libseccomp.so.2"):
            blob = candidate.read(PREFIX + label)
            dump = elf(blob)
            assert re.search(rf"Class:\s+ELF{bits}\b", dump)
            assert re.search(rf"Machine:\s+{machine}\b", dump)
            assert b"/home/ubuntu/GitHub/" not in blob
            if arch == "ng":
                assert "hard-float ABI" in dump
            assert not re.search(r"GNU_STACK\s+.*\bRWE\b", dump)
            needed = set(re.findall(r"Shared library: \[([^]]+)\]", dump))
            if label.startswith("runtime/"):
                assert interpreter in dump and {"libc.so.6", "libseccomp.so.2"} <= needed
                assert needed <= {"libc.so.6", "libseccomp.so.2", interpreter.rsplit("/", 1)[-1]}
                assert "[$ORIGIN/../lib]" in dump
                assert stat.S_IMODE(candidate.getinfo(PREFIX + label).external_attr >> 16) == 0o755
            else:
                assert "Library soname: [libseccomp.so.2]" in dump and needed <= {"libc.so.6", interpreter.rsplit("/", 1)[-1]}
                assert "(RUNPATH)" not in dump and "(RPATH)" not in dump
                assert re.search(r"\bGLOBAL\s+DEFAULT\s+\d+\s+seccomp_load\b", dump)
        print(arch, new, new.stat().st_size, sha256(new.read_bytes()).hexdigest(),
              "22 ELF intactos, 2 nuevos", sep="\t")
