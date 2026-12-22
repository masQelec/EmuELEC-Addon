"""Reproduce the pinned Flycast dependency inventory."""
import argparse
import hashlib
import json
import re
from pathlib import Path
REVISION = "bf2bd7efed41e9f3367a764c2d90fcaa9c38a1f9"
BLOB = "7b12c1bbbea51fd6f71bf83a05e74159cb74bb19"
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|/\*[\s\S]*?\*/|//[^\n]*|[{},]|[^\s{},"]+')

def extract(raw):
    if hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != BLOB:
        raise ValueError("Unexpected source blob")
    depth = 0
    records = []
    def string(value):
        return None if not value or value == "nullptr" else json.loads(value)
    for token in TOKEN.findall(raw.decode("utf-8").split("const Game Games[] =", 1)[1]):
        if token.startswith(("//", "/*")):
            continue
        if token == "{":
            depth += 1
            if depth == 2:
                fields, field = [], []
            elif depth > 2:
                field.append(token)
        elif token == "}":
            if depth == 2:
                if field:
                    fields.append(" ".join(field))
                if fields[0] != "nullptr":
                    records.append(dict(name=string(fields[0]), parent=string(fields[1]),
                                        bios=string(fields[5]), type=fields[6],
                                        disk=string(fields[9]) if len(fields) > 9 else None))
            elif depth > 2:
                field.append(token)
            depth -= 1
        elif depth == 2 and token == ",":
            fields.append(" ".join(field))
            field = []
        elif depth >= 2:
            field.append(token)
    if depth or len(records) != 354 or len({r["name"] for r in records}) != 353:
        raise ValueError("Incomplete registry")
    if [r["name"] for r in records if r["name"] == "shors2k2"] != ["shors2k2"] * 2:
        raise ValueError("Unexpected duplicate")
    return dict(schema_version=1, revision=REVISION, source_blob=BLOB, games=records)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(extract(args.source.read_bytes()), indent=2, ensure_ascii=False) + "\n")
