"""Check 0.0.5 against 0.0.4, including every reused ELF and entry mode."""
from hashlib import sha256
from pathlib import Path
import stat
from zipfile import ZipFile
from xml.etree import ElementTree as ET

addon = "script.masqelec.retro.prototype"
prefix = addon + "/"
added = {prefix + item for item in ("runtime/storage-setup.py",
                                    "recovery/masqelec-retro-storage.service",
                                    "recovery/var-lib-private-masqelec_retro.mount")}
changed = {prefix + item for item in ("addon.xml", "README.txt", "SHA256SUMS",
                                      "runtime/seccomp-launch", "runtime/supervisor.py", "runtime/frontend.sh")}
for arch in ("ng", "ne"):
    path = Path(f"releases/{addon}-0.0.5-{arch}.zip").resolve()
    old_path = path.with_name(path.name.replace("0.0.5", "0.0.4"))
    with ZipFile(path) as new, ZipFile(old_path) as old:
        assert new.testzip() is None
        names = set(new.namelist())
        assert len(names) == len(new.infolist()) and names == set(old.namelist()) | added
        assert {name for name in old.namelist() if old.read(name) != new.read(name)} == changed
        for item in new.infolist():
            assert item.filename.startswith(prefix) and ".." not in item.filename.split("/")
            mode = item.external_attr >> 16
            assert stat.S_ISREG(mode) and stat.S_IMODE(mode) in {0o644, 0o755}
            if item.filename not in added:
                assert mode == old.getinfo(item.filename).external_attr >> 16
        verified = set()
        for row in new.read(prefix + "SHA256SUMS").decode().splitlines():
            digest, file = row.split(maxsplit=1)
            key = prefix + file.removeprefix("./")
            assert key not in verified and sha256(new.read(key)).hexdigest() == digest
            verified.add(key)
        assert verified == names - {prefix + "SHA256SUMS"}
        xml = ET.fromstring(new.read(prefix + "addon.xml"))
        assert xml.attrib == {**ET.fromstring(old.read(prefix + "addon.xml")).attrib, "version": "0.0.5"}
        assert [node.attrib["point"] for node in xml.findall("extension")] == [
            "xbmc.python.script", "xbmc.addon.metadata"]
        elf = [name for name in names if new.read(name).startswith(b"\x7fELF")]
        assert len(elf) == 24 and [name for name in elf if name in changed] == [prefix + "runtime/seccomp-launch"]
        print(arch, path, path.stat().st_size, sha256(path.read_bytes()).hexdigest(), "23 ELF intactos, 1 corregido", sep="\t")
