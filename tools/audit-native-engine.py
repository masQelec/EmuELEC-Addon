#!/usr/bin/env python3
"""Read-only proof of the R26 pause engine through pinned historical NG ZIPs."""
import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from native_registry import R26_PACKAGED_SHA256, elf_abi
from native_runtime import ENGINE, ENGINE_LIMIT, RECEIPT, PACKAGE_FILES, parse_manifest

ROOT = "script.emuelec.masqelec/"
# Source pins already used by the historical repackagers. No dynamic pin
# discovery from the local machine, receipt, Cloud catalogue or CLI.
ARCHIVES = {
    "1.0.31": "bd9107af98ff8a1a8767395c1c75dad4dc6e1fd63681f6ff0c68e388397df4e7",
    "1.0.33": "cfa021a9a2069ad050d0dfa73d31968c10e7e1653abbb3bbafada18314d1736f",
    "1.0.35": "588558d64c41304cc5dbf452417d6efb8049f994198719e66340091ce67d6a3a",
    "1.0.36": "f2ef98d6670490338bb69c952be3accddd816392379001b091fa10f84399babc",
}
R26_MANIFEST = "4a5c3e4b35ce0bc662594550466e94f207783bcbc57c83ce7392fb81345b21d3"


def audit(path, version):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != ARCHIVES[version]:
            raise ValueError("Unaccredited historical ZIP: " + version)
        source.seek(0)
        with ZipFile(source) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError("Duplicate historical ZIP members")

            def read(name, limit):
                info = archive.getinfo(ROOT + name)
                if info.file_size > limit:
                    raise ValueError("Oversized historical member: " + name)
                return archive.read(info)

            manifest = read("SHA256SUMS", 262144)
            if version == "1.0.31" and hashlib.sha256(manifest).hexdigest() != R26_MANIFEST:
                raise ValueError("R26 original manifest mismatch")
            records = parse_manifest(manifest)
            def checked(name, limit):
                data = read(name, limit)
                if hashlib.sha256(data).hexdigest() != records.get(name):
                    raise ValueError("Historical member mismatch: " + name)
                return data

            if (ElementTree.fromstring(checked("addon.xml", 65536)).get("version") != version
                    or checked("platform.txt", 128).strip() != b"Amlogic-ng.arm"):
                raise ValueError("Historical version/target mismatch")
            receipt = json.loads(checked(RECEIPT, 16384))
            files = receipt.get("files", {})
            if (receipt.get("schema") != "emuelec-native-runtime/2" or receipt.get("platform") != "ng"
                    or set(files) != set(PACKAGE_FILES) | {ENGINE}
                    or any(records.get(n) != h for n,h in files.items())):
                raise ValueError("Historical native receipt mismatch")
            data = checked(ENGINE, ENGINE_LIMIT)
            if elf_abi(data[:64]) != "aarch64":
                raise ValueError("Historical engine ABI mismatch")
            digest = hashlib.sha256(data).hexdigest()
            if digest != R26_PACKAGED_SHA256:
                raise ValueError("NATIVE_ENGINE_PROVENANCE_MISMATCH " + digest)
            return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=ARCHIVES)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    digest = audit(args.archive, args.version)
    print(f"NATIVE_ENGINE_ARCHIVE=PASS version={args.version} sha256={digest}")


if __name__ == "__main__":
    main()
