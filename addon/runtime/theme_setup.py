"""Seed self-contained default themes without replacing user content."""
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

# -I omits the script directory; use only the trusted packaged runtime.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

from profiles import state_directory, directory

DEFAULTS = ("emuelec-ligero", "emuelec-contraste")

def seed(source, home):
    target = directory(home / "themes", home)
    if (source / "iconic-es/theme.xml").is_file():
        # The complete immutable theme is available through system.themes.
        return
    for name in DEFAULTS:
        destination = target / name
        if os.path.lexists(destination):
            continue
        with TemporaryDirectory(dir=target, prefix=".theme-") as work:
            staged = Path(work) / name
            staged.mkdir(mode=0o700)
            for filename in ("theme.xml", "white.png"):
                fd = os.open(source / name / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
                        raise ValueError("Invalid bundled theme asset")
                    raw = stream.read(65537)
                    if len(raw) > 65536:
                        raise ValueError("Oversized bundled theme asset")
                with (staged / filename).open("xb") as output:
                    output.write(raw)
            if not os.path.lexists(destination):
                staged.rename(destination)

if __name__ == "__main__":
    try:
        seed(Path(sys.argv[1]), state_directory(sys.argv[2]))
    except (OSError, ValueError):
        print("EmuELEC: bundled theme initialization unavailable", file=sys.stderr)
