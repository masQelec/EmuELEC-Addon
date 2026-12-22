"""Directed checks for cross-ABI make arguments, not emulator execution."""
import importlib.util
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
            self.assertIn("ARCH=arm" if arch == "ng" else "ARCH=arm64", args)

    def test_mupen_uses_gles_without_parallel_rdp(self):
        for arch in ("ng", "ne"):
            args = self.command("mupen64plus-next", arch)
            self.assertIn("platform=AMLG12B" if arch == "ng" else "platform=arm64_cortex_a53_gles3", args)
            self.assertIn("HAVE_PARALLEL_RDP=0", args)
            self.assertIn("HAVE_PARALLEL_RSP=0", args)

    def test_picodrive_c_port(self):
        for arch in ("ng", "ne"):
            args = self.command("picodrive", arch)
            self.assertIn("Makefile.libretro", args)
            self.assertIn("NO_ARM_ASM=1", args)
            self.assertIn("ARCH=arm" if arch == "ng" else "ARCH=aarch64", args)

    def test_sdk_probe_is_read_only(self):
        with tempfile.TemporaryDirectory() as work:
            builder.probe_sdk("ng", Path(work))
            self.assertEqual(list(Path(work).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
