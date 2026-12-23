"""Import the exact original Iconic ES archive into the candidate."""
import hashlib
from pathlib import PurePosixPath
import stat
from zipfile import ZipFile

SHA256 = "02dff428ae90ed8829a28722cfb58d20f416a20d2ca5d1f6ed7e6215aa13c84e"
NAME = "iconic-es"

def assets(path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            raise ValueError("Unexpected Iconic ES archive digest")
        stream.seek(0)
        with ZipFile(stream) as archive:
            members = archive.infolist()
            roots = [PurePosixPath(i.filename).parent for i in members
                     if PurePosixPath(i.filename).name == "theme.xml" and not i.is_dir()]
            if not roots:
                raise ValueError("Missing theme.xml")
            root = min(roots, key=lambda p: len(p.parts))
            seen = set()
            for item in members:
                p = PurePosixPath(item.filename)
                if p.is_absolute() or ".." in p.parts or "\\" in item.filename or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError("Unsafe theme archive member")
                if item.is_dir() or not p.is_relative_to(root):
                    continue
                rel = p.relative_to(root)
                name = f"bin/themes/{NAME}/{rel}"
                if name in seen:
                    raise ValueError("Duplicate theme asset")
                seen.add(name)
                yield name, archive.read(item)
