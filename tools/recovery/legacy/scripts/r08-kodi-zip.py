"""Write a deterministic Kodi addon ZIP with file aliases expanded."""
from pathlib import Path
import sys
import zipfile

root = Path(sys.argv[1]).resolve()
name = "script.masqelec.retro.prototype"
with zipfile.ZipFile(sys.argv[2], "w", compression=zipfile.ZIP_DEFLATED) as output:
    for path in sorted(root.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        target = path.resolve(strict=True)
        if not target.is_file() or not target.is_relative_to(root):
            raise SystemExit(f"Entrada no portable: {path}")
        item = zipfile.ZipInfo(f"{name}/{path.relative_to(root).as_posix()}", (1980, 1, 1, 0, 0, 0))
        item.compress_type = zipfile.ZIP_DEFLATED
        item.create_system = 3
        item.external_attr = (target.stat().st_mode & 0xFFFF) << 16
        output.writestr(item, target.read_bytes())
