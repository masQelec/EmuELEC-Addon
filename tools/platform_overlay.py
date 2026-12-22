"""Explicit development overlay; PicoDrive restricts use to non-commercial purposes."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "build_platform_cores", Path(__file__).with_name("build-platform-cores.py"))
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def verified_files(work, arch):
    """Reuse the builder's exact pins and verifier, never arbitrary binaries."""
    result = {}
    for core, (repo, revision, archive, license_name, binary_name, _) in builder.CORES.items():
        source = Path(work) / arch / core / "artifact"
        files = builder.verified_artifact(source, core, arch)
        result[f"cores/{binary_name}"] = files[binary_name]
        result[f"licenses/{core}/{license_name}"] = files[license_name]
        expected, _, _ = builder.REUSE_PINS[(arch, core)]
        result[f"licenses/{core}/source.json"] = (json.dumps({
            "source": f"https://github.com/{repo}/archive/{revision}.tar.gz",
            "revision": revision, "archive_sha256": archive, "binary_sha256": expected,
            "noncommercial": core == "picodrive",
        }, indent=2, sort_keys=True) + "\n").encode()
    return result
