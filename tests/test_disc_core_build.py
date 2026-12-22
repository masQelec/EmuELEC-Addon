"""Directed host checks of the pinned, isolated CMake build plan."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "disc_cores", Path(__file__).resolve().parents[1] / "tools/build-disc-cores.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class DiscBuild(unittest.TestCase):
    def options(self, core, arch):
        tools = {name: "/sdk/" + name for name in ("gcc", "g++", "ar", "ranlib")}
        return dict(arg[2:].split("=", 1) for arg in builder.cmake_options(core, arch, tools, Path("/sysroot")))

    def test_shared_libraries(self):
        dynamic = " 0x00000001 (NEEDED) Shared library: [libc.so.6]\n 0x00000001 (NEEDED) Shared library: [libm.so.6]"
        self.assertEqual(builder.shared_libraries(dynamic), ["libc.so.6", "libm.so.6"])

    def test_explicit_target_and_search_boundaries(self):
        for core in builder.CORES:
            for arch in ("ng", "ne"):
                with self.subTest(core=core, arch=arch):
                    opts = self.options(core, arch)
                    self.assertEqual(opts["CMAKE_SYSTEM_PROCESSOR"], "armv7" if arch == "ng" else "aarch64")
                    self.assertEqual(opts["CMAKE_SYSROOT"], "/sysroot")
                    self.assertEqual(opts["CMAKE_C_COMPILER"], "/sdk/gcc")
                    self.assertEqual(opts["CMAKE_FIND_ROOT_PATH_MODE_PROGRAM"], "NEVER")
                    for kind in ("LIBRARY", "INCLUDE", "PACKAGE"):
                        self.assertEqual(opts[f"CMAKE_FIND_ROOT_PATH_MODE_{kind}"], "ONLY")
                    self.assertEqual(opts["LIBRETRO"], "ON")
                    self.assertEqual(opts["CMAKE_SKIP_RPATH"], "ON")
                    for kind in ("C", "CXX", "ASM"):
                        flags = opts[f"CMAKE_{kind}_FLAGS_INIT"]
                        self.assertEqual("-mfloat-abi=hard" in flags, arch == "ng")
                        self.assertEqual("-mno-outline-atomics" in flags, arch == "ne")

    def test_flycast_embedded_libs_and_gles(self):
        opts = self.options("flycast", "ng")
        self.assertEqual(opts["USE_GLES"], "ON")
        for key in ("USE_VULKAN", "USE_HOST_SDL", "USE_HOST_LIBZIP", "USE_HOST_LIBCHDR",
                    "WITH_SYSTEM_ZLIB", "WITH_SYSTEM_ZSTD", "USE_OPENMP"):
            self.assertEqual(opts[key], "OFF")
        self.assertIn("core/deps/libchdr", builder.CORES["flycast"]["modules"])
        self.assertNotIn("core/deps/SDL", builder.CORES["flycast"]["modules"])

    def test_ppsspp_system_ffmpeg_bundled_png_zip(self):
        for arch in ("ng", "ne"):
            opts = self.options("ppsspp", arch)
            self.assertEqual(opts["USE_SYSTEM_FFMPEG"], "ON")
            self.assertEqual(opts["ARMV7"], "ON" if arch == "ng" else "OFF")
            self.assertEqual(opts["ARM64"], "OFF" if arch == "ng" else "ON")
            for key in ("USE_SYSTEM_LIBPNG", "USE_SYSTEM_LIBZIP", "USING_X11_VULKAN", "VULKAN",
                        "HEADLESS", "UNITTEST", "OPENXR", "USE_MINIUPNPC"):
                self.assertEqual(opts[key], "OFF")
        self.assertIn("ext/OpenXR-SDK", builder.CORES["ppsspp"]["modules"])
        self.assertIn("ext/miniupnp", builder.CORES["ppsspp"]["modules"])
        self.assertNotIn("ffmpeg", builder.CORES["ppsspp"]["modules"])
        self.assertIn("libretro/libretro-common", builder.CORES["ppsspp"]["modules"])

    def test_target_pkg_config_and_clean_env(self):
        with patch.dict(os.environ, {"CFLAGS": "-I/host", "PKG_CONFIG_PATH": "/host",
                                     "CMAKE_PREFIX_PATH": "/host", "CPATH": "/host"}):
            env = builder.sdk_environment(Path("/target"))
        self.assertEqual(env["PKG_CONFIG_SYSROOT_DIR"], "/target")
        self.assertTrue(all(path.startswith("/target/") for path in env["PKG_CONFIG_LIBDIR"].split(os.pathsep)))
        for key in ("CFLAGS", "PKG_CONFIG_PATH", "CMAKE_PREFIX_PATH", "CPATH"):
            self.assertNotIn(key, env)

    def test_pins_and_submodules_reject_mismatch(self):
        for core, info in builder.CORES.items():
            self.assertRegex(info["revision"], "^[0-9a-f]{40}$")
            self.assertRegex(info["license_blob"], "^[0-9a-f]{40}$")
            with tempfile.TemporaryDirectory() as work, patch.object(builder, "run") as run:
                with patch.object(builder, "git", side_effect=[info["revision"], "+bad path"]):
                    with self.assertRaisesRegex(ValueError, "Submodule"):
                        builder.checkout(Path(work), core)
                submodule_command = run.call_args.args[0]
                self.assertIn("--recursive", submodule_command)
                self.assertNotIn("--remote", submodule_command)
                self.assertEqual(submodule_command[submodule_command.index("--") + 1:], info["modules"])

if __name__ == "__main__":
    unittest.main()
