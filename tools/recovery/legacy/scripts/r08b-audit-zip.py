"""Check installation metadata and unchanged native objects without executing them."""
from collections import Counter
import hashlib
from pathlib import Path, PurePosixPath
import stat
import xml.etree.ElementTree as ET
import zipfile

ADDON = "script.masqelec.retro.prototype"
ROOT = ADDON + "/"


for target, platform in (("ng", "Amlogic-ng.arm"), ("ne", "Amlogic-ne.aarch64")):
    new = Path.cwd() / f"releases/{ADDON}-0.0.2-{target}.zip"
    old = new.with_name(f"{ADDON}-0.0.1-{target}.zip")
    with zipfile.ZipFile(new) as candidate, zipfile.ZipFile(old) as baseline:
        assert candidate.testzip() is None
        entries = candidate.infolist()
        names = {item.filename for item in entries}
        assert len(entries) == len(names)
        for item in entries:
            path = PurePosixPath(item.filename)
            assert path.parts[0] == ADDON and ".." not in path.parts
            mode = item.external_attr >> 16
            assert stat.S_ISREG(mode) and stat.S_IMODE(mode) in {0o644, 0o755}
        metadata = ET.fromstring(candidate.read(ROOT + "addon.xml"))
        assert metadata.get("id") == ADDON and metadata.get("version") == "0.0.2"
        extensions = list(metadata.findall("./extension"))
        assert [(node.get("point"), node.get("library")) for node in extensions] == [
            ("xbmc.python.script", "default.py"), ("xbmc.addon.metadata", None)]
        assert candidate.read(ROOT + "platform.txt").decode().strip() == platform
        checked = set()
        for line in candidate.read(ROOT + "SHA256SUMS").decode().splitlines():
            expected, path = line.split(maxsplit=1)
            entry = ROOT + path.removeprefix("./")
            assert entry not in checked
            checked.add(entry)
            assert hashlib.sha256(candidate.read(entry)).hexdigest() == expected
        assert checked == names - {ROOT + "SHA256SUMS"}
        native = 0
        for item in entries:
            content = candidate.read(item)
            if content.startswith(b"\x7fELF"):
                assert not any(part in content for part in (b"/home/ubuntu/GitHub/", b"/opt/emuelec-lab/"))
                assert not PurePosixPath(item.filename).name.lower().startswith(
                    ("libmali", "libegl", "libgles"))
                if item.filename == ROOT + "bin/emulationstation":
                    assert content != baseline.read(item.filename)
                else:
                    assert content == baseline.read(item.filename)
                native += 1
        assert native == 22
        for path in ("runtime/supervisor.py", "runtime/frontend.sh", "runtime/retro-kodi-launch"):
            assert stat.S_IMODE(candidate.getinfo(ROOT + path).external_attr >> 16) == 0o755
        permissions = Counter(oct(stat.S_IMODE(i.external_attr >> 16)) for i in entries)
        expanded = sum(item.file_size for item in entries)
        print(f"{target}\t{new}\t{new.stat().st_size}\t{expanded}\t"
              f"{hashlib.sha256(new.read_bytes()).hexdigest()}\tELF={native}\tmodos={dict(permissions)}")
