"""Directed checks for cross-ABI make arguments, not emulator execution."""
import hashlib
import importlib.util
import json
import struct
from unittest.mock import patch
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "platform_cores", Path(__file__).resolve().parents[1] / "tools/build-platform-cores.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class BuildArguments(unittest.TestCase):
    def command(self, core, arch):
        tools = {name: "/sdk/bin/target-" + name for name in ("gcc", "g++", "ar", "ranlib", "nm")}
        return builder.command_for(core, arch, tools, Path("/sdk/sysroot"), 4)

    def test_explicit_cpu_and_compilers(self):
        for core in builder.CORES:
            for arch in ("ng", "ne"):
                with self.subTest(core=core, arch=arch):
                    args = self.command(core, arch)
                    self.assertIn("CC=/sdk/bin/target-gcc --sysroot=/sdk/sysroot", args)
                    self.assertIn("CXX=/sdk/bin/target-g++ --sysroot=/sdk/sysroot", args)
                    self.assertIn("-j4", args)
                    self.assertEqual("-mfloat-abi=hard" in args[1], arch == "ng")

    def test_melonds_offline_software(self):
        for arch in ("ng", "ne"):
            args = self.command("melonds", arch)
            self.assertIn("HAVE_OPENGL=0", args)
            self.assertIn("HAVE_WIFI=0", args)
            self.assertIn("-include functional", args[2])
            self.assertNotIn("-include functional", args[1])
            self.assertEqual("-mno-outline-atomics" in args[1], arch == "ne")
            self.assertEqual("-mno-outline-atomics" in args[2], arch == "ne")
            self.assertIn("ARCH=arm" if arch == "ng" else "ARCH=arm64", args)

    def test_mupen_uses_gles_without_parallel_rdp(self):
        for arch in ("ng", "ne"):
            args = self.command("mupen64plus-next", arch)
            self.assertIn("platform=AMLG12B" if arch == "ng" else "platform=arm64_cortex_a53_gles3", args)
            self.assertIn("HAVE_PARALLEL_RDP=0", args)
            self.assertIn("HAVE_PARALLEL_RSP=0", args)
            self.assertEqual("-mno-outline-atomics" in args[1], arch == "ne")
            self.assertEqual("-mno-outline-atomics" in args[2], arch == "ne")

    def test_picodrive_c_port(self):
        for arch in ("ng", "ne"):
            args = self.command("picodrive", arch)
            self.assertIn("Makefile.libretro", args)
            self.assertIn("NO_ARM_ASM=1", args)
            self.assertIn("GIT_REVISION=-d96dd4c", args)
            self.assertIn("ARCH=arm" if arch == "ng" else "ARCH=aarch64", args)

    def test_prior_source_is_verified_and_reused(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            core = "picodrive"
            repo, rev, _, license_name, binary, package = builder.CORES[core]
            archive = root / f"{core}-{rev}.tar.gz"
            archive.write_bytes(b"fixture")
            sha = hashlib.sha256(b"fixture").hexdigest()
            with patch.dict(builder.CORES, {core: (repo, rev, sha, license_name, binary, package)}):
                self.assertEqual(builder.archive_for(root, [], core, [root / "missing", root]), archive)
                archive.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    builder.archive_for(root, [], core, [root / "missing", root])

    def test_retry_reuses_only_pinned_success(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            core, arch = "mupen64plus-next", "ng"
            prior, output = root / "prior", root / "new"
            repo, rev, source_sha, license_name, binary_name, _ = builder.CORES[core]
            folder = prior / arch / core / "artifact"
            folder.mkdir(parents=True)
            data = bytearray(64)
            data[:7] = b"\x7fELF\x01\x01\x01"
            struct.pack_into("<HH", data, 16, 3, 40)
            struct.pack_into("<I", data, 36, 0x400)
            binary = folder / binary_name
            binary.write_bytes(data)
            license_data = b"fixture license"
            (folder / license_name).write_bytes(license_data)
            binary_sha = hashlib.sha256(data).hexdigest()
            license_sha = hashlib.sha256(license_data).hexdigest()
            blob = hashlib.sha1(f"blob {len(license_data)}\0".encode() + license_data).hexdigest()
            receipt = {"arch": arch, "core": core, "source": repo, "revision": rev,
                       "archive_sha256": source_sha, "sha256": binary_sha, "bytes": len(data),
                       "needed": ["libc.so.6"], "license_sha256": license_sha}
            (folder / "core-build.json").write_text(json.dumps(receipt))
            with patch.dict(builder.REUSE_PINS, {(arch, core): (binary_sha, blob, {"libc.so.6"})}):
                self.assertTrue(builder.reuse_candidate([root / "missing", prior], output, core, arch))
                self.assertEqual((output / arch / core / "artifact" / binary_name).read_bytes(), data)
                self.assertFalse(builder.reuse_candidate(prior, output, core, "ne"))
                binary.write_bytes(b"tampered")
                with self.assertRaises(ValueError):
                    builder.reuse_candidate([root / "missing", prior], output, core, arch)

    def test_sdk_probe_is_read_only(self):
        with tempfile.TemporaryDirectory() as work:
            builder.probe_sdk("ng", Path(work))
            self.assertEqual(list(Path(work).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
