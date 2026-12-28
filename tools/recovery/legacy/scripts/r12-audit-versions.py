#!/usr/bin/env python3
"""Compare ELF version requirements with a staged private prefix."""
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys


def versions(path):
    definitions = set()
    needs = defaultdict(set)
    section = None
    provider = None
    data = subprocess.check_output(["readelf", "--wide", "--version-info", path], text=True)
    for line in data.splitlines():
        if line.startswith("Version definition "):
            section = "definitions"
        elif line.startswith("Version needs "):
            section = "needs"
        elif line.startswith("Version symbols "):
            section = None
        match = re.search(r"File: (\S+)", line)
        if section == "needs" and match:
            provider = match[1]
        match = re.search(r"Name: (\S+)", line)
        if match and section == "definitions":
            definitions.add(match[1])
        elif match and section == "needs" and provider:
            needs[provider].add(match[1])
    return definitions, needs


root = Path(sys.argv[1])
providers = {path.name: versions(path)[0] for path in (root / "lib").iterdir()}
errors = []
for path in sorted((*root.glob("bin/*"), *root.glob("lib/*"))):
    if path.is_symlink():
        continue
    for provider, needed in versions(path)[1].items():
        missing = needed - providers.get(provider, set())
        if missing:
            errors.append(f"{path.name}: {provider}: {', '.join(sorted(missing))}")
        else:
            print("PASS", path.name, provider, " ".join(sorted(needed)))
if errors:
    raise SystemExit("\n".join(errors))
