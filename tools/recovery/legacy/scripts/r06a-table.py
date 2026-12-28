"""Produce the reproducible revision and size table for the comparison."""
import datetime
from pathlib import Path
import re
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ALIASES = {"genesis-plus-gx": "genplus", "pcsx_rearmed": "pcsx-rearmed"}
LAKKA = {"genesis-plus-gx": "genesis_plus_gx"}
KO = ROOT.parent / "KodiELEC/packages/emulation"
LK = ROOT / "references/r06a/lakka/packages/lakka/libretro_cores"


def recipe(path):
    if not path.is_file():
        return "—"
    return re.search(r'^PKG_VERSION="([^"]+)', path.read_text(), re.M)[1]


def size(path):
    return str(path.stat().st_size) if path.is_file() else "—"


def official(target, alias):
    root = ROOT / f"references/r06a/{target}"
    candidates = sorted(root.glob(f"game.libretro.{alias}-*.zip"))
    if not candidates:
        return "—"
    path = candidates[0]
    with zipfile.ZipFile(path) as archive:
        date = archive.getinfo(f"game.libretro.{alias}/addon.xml").date_time
    return f"{path.stem.split('-')[-1]} ({date[0]:04}-{date[1]:02}-{date[2]:02})"


def main():
    print("| Core | Upstream y revisión privada EmuELEC | Fecha del tarball | KodiELEC | Lakka/spleen1981 | Licencia declarada | ZIP oficial NG / NE | ELF oficial NG / NE (B) | ELF privado NG / NE (B) |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in (ROOT / "audit/r06/revisions.tsv").read_text().splitlines():
        name, repo, revision, license = row.split("\t")
        alias = ALIASES.get(name, name)
        archive = ROOT / f"sources/cores/{name}-{revision}.tar.gz"
        with tarfile.open(archive, "r|gz") as source:
            date = datetime.datetime.fromtimestamp(source.next().mtime, datetime.timezone.utc).date()
        kodi = recipe(KO / f"libretro-{alias}/package.mk")
        lakka = recipe(LK / LAKKA.get(name, name) / "package.mk")
        indexes = "/".join(official(p, alias) for p in ("ng", "ne"))
        sizes = "/".join(size(ROOT / f"audit/r06a/elf/{p}-game.libretro.{alias}.so") for p in ("ng", "ne"))
        pattern = {"genesis-plus-gx": "genesis_plus_gx"}.get(name, name)
        local = "/".join(size(ROOT / f"build/r06-{p}/cores/{pattern}_libretro.so") for p in ("ng", "ne"))
        print(f"| {name} | [{repo}](https://github.com/{repo}) `{revision}` | {date} | `{kodi}` | `{lakka}` | {license} | {indexes} | {sizes} | {local} |")


if __name__ == "__main__":
    main()
