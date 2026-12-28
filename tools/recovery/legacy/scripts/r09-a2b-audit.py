"""Verify 0.0.3 archives against the audited 0.0.2 baseline."""
import hashlib
from pathlib import Path, PurePosixPath
import stat
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ADDON = "script.masqelec.retro.prototype"
ROOT = ADDON + "/"
CHANGED = {"SHA256SUMS", "addon.xml", "README.txt", "runtime/supervisor.py",
           "runtime/frontend.sh", "runtime/retro-kodi-launch"}

for target, platform in (("ng", "Amlogic-ng.arm"), ("ne", "Amlogic-ne.aarch64")):
    new = Path(f"releases/{ADDON}-0.0.3-{target}.zip").resolve()
    old = new.with_name(new.name.replace("0.0.3", "0.0.2"))
    with ZipFile(new) as candidate, ZipFile(old) as baseline:
        assert candidate.testzip() is None
        members = candidate.infolist()
        names = {member.filename for member in members}
        assert len(names) == len(members) and names == set(baseline.namelist())
        for member in members:
            mode = member.external_attr >> 16
            assert stat.S_ISREG(mode) and stat.S_IMODE(mode) in {0o644, 0o755}
            assert mode == baseline.getinfo(member.filename).external_attr >> 16
            path = PurePosixPath(member.filename)
            assert path.parts[0] == ADDON and ".." not in path.parts
        addon = ET.fromstring(candidate.read(ROOT + "addon.xml"))
        assert addon.attrib["id"] == ADDON and addon.attrib["version"] == "0.0.3"
        assert [node.attrib["point"] for node in addon.findall("extension")] == [
            "xbmc.python.script", "xbmc.addon.metadata"]
        assert candidate.read(ROOT + "platform.txt").decode().strip() == platform
        verified = set()
        for line in candidate.read(ROOT + "SHA256SUMS").decode().splitlines():
            sha, path = line.split(maxsplit=1)
            key = ROOT + path.removeprefix("./")
            assert key not in verified and hashlib.sha256(candidate.read(key)).hexdigest() == sha
            verified.add(key)
        assert verified == names - {ROOT + "SHA256SUMS"}
        native = 0
        actual_changes = set()
        for name in names:
            content = candidate.read(name)
            if content != baseline.read(name):
                actual_changes.add(name.removeprefix(ROOT))
            if content.startswith(b"\x7fELF"):
                native += 1
                assert name.removeprefix(ROOT) not in actual_changes
                assert not PurePosixPath(name).name.lower().startswith(("libmali", "libegl", "libgles"))
        assert native == 22 and actual_changes == CHANGED
        print(target, new, new.stat().st_size, sum(m.file_size for m in members),
              hashlib.sha256(new.read_bytes()).hexdigest(), f"ELF={native}", sep="\t")
