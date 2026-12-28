"""Verify the minimal ZIP delta and compatibility of the private SDL2 ABI."""
import hashlib
from importlib import import_module
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

elf = import_module("elf-closure")
ADDON = "script.masqelec.retro.prototype"
PREFIX = ADDON + "/"
SDL = ("lib/libSDL2-2.0.so.0", "lib/libSDL2-2.0.so.0.3200.10")
CHANGED = {"addon.xml", "README.txt", "SHA256SUMS", "runtime/frontend.sh", "config/nes.cfg", *SDL}

for arch in ("ng", "ne"):
    path = Path(f"releases/{ADDON}-0.0.6-{arch}.zip").resolve()
    old_path = path.with_name(path.name.replace("0.0.6", "0.0.5"))
    with ZipFile(path) as new, ZipFile(old_path) as old:
        assert not new.testzip()
        names = set(new.namelist())
        assert len(names) == len(new.infolist()) and names == set(old.namelist())
        changed = {name.removeprefix(PREFIX) for name in names if old.read(name) != new.read(name)}
        assert changed == CHANGED, changed
        for member in new.infolist():
            assert member.filename.startswith(PREFIX) and ".." not in member.filename.split("/")
            mode = member.external_attr >> 16
            assert stat.S_ISREG(mode) and stat.S_IMODE(mode) in {0o644, 0o755}
            assert mode == old.getinfo(member.filename).external_attr >> 16
        verified = set()
        for row in new.read(PREFIX + "SHA256SUMS").decode().splitlines():
            sha, file = row.split(maxsplit=1)
            key = PREFIX + file.removeprefix("./")
            assert key not in verified and hashlib.sha256(new.read(key)).hexdigest() == sha
            verified.add(key)
        assert verified == names - {PREFIX + "SHA256SUMS"}
        xml = ElementTree.fromstring(new.read(PREFIX + "addon.xml"))
        assert xml.attrib == {**ElementTree.fromstring(old.read(PREFIX + "addon.xml")).attrib,
                              "version": "0.0.6"}
        assert [node.attrib["point"] for node in xml.findall("extension")] == [
            "xbmc.python.script", "xbmc.addon.metadata"]
        blob = new.read(PREFIX + SDL[0])
        assert blob == new.read(PREFIX + SDL[1]) and b"/home/ubuntu/GitHub/" not in blob
        with TemporaryDirectory() as work:
            prior, current = Path(work, "old"), Path(work, "new")
            prior.write_bytes(old.read(PREFIX + SDL[0]))
            current.write_bytes(blob)
            assert elf.identity(prior) == elf.identity(current)
            old_exports, old_imports = elf.symbols(prior)
            exports, imports = elf.symbols(current)
            assert old_exports <= exports and imports <= old_imports
        print(arch, path, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest(),
              "22 ELF intactos, SDL2 y su alias corregidos; ABI PASS", sep="\t")
