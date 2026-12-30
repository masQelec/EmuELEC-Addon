import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / "tools/sdk"

class PersistentSDK(unittest.TestCase):
    def test_pins_and_targets(self):
        evidence = json.loads((SDK / "evidence.json").read_text())
        self.assertEqual(evidence["targets"]["ng"], "armv8a-libreelec-linux-gnueabihf")
        self.assertEqual(evidence["targets"]["ng-native"], evidence["targets"]["ne"])
        self.assertEqual(evidence["native_minimum_kernel"], "4.9.0")
        self.assertEqual(len((SDK / "native-sources.sha256").read_text().splitlines()), 2)
        for script in SDK.glob("*.sh"):
            subprocess.run(["bash", "-n", str(script)], check=True)

    def test_cross_environment_rejects_wrong_target(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "bin").mkdir()
            (root / "usr/include").mkdir(parents=True)
            cc = root / "bin/aarch64-libreelec-linux-gnu-gcc"
            cc.write_text("#!/bin/sh\ncase $1 in -dumpmachine) echo arm-linux;; -dumpfullversion) echo 13.2.0;; esac\n")
            cc.chmod(0o755)
            res = subprocess.run(["bash", "-c", 'source "$1"; SDK_TOOLCHAIN="$2"; sdk_env ng-native',
                                  "_", str(SDK / "env.sh"), work], capture_output=True)
            self.assertNotEqual(res.returncode, 0)

    def fake_sdk(self, work):
        root = Path(work)
        for platform, target in (("ng.arm", "armv8a-libreelec-linux-gnueabihf"),
                                 ("ne.aarch64", "aarch64-libreelec-linux-gnu")):
            toolchain = root / "kodi" / ("build.CoreELEC-Amlogic-" + platform + "-21") / "toolchain"
            (toolchain / "bin").mkdir(parents=True)
            (toolchain / "sysroot/usr/include").mkdir(parents=True)
            cc = toolchain / "bin" / (target + "-gcc")
            cc.write_text(f'''#!/bin/sh
case "$1" in
-dumpmachine) echo {target};;
-dumpfullversion) echo 13.2.0;;
-print-sysroot) echo "{toolchain}/sysroot";;
--version) echo fixture-gcc;;
*) exit 12;;
esac
''')
            cc.chmod(0o755)
            for name in ("python3", "git", "readelf"):
                tool = toolchain / "bin" / name
                tool.write_text("#!/bin/sh\nexit 97\n")
                tool.chmod(0o755)
        return root

    def run_shell(self, command, root, *args):
        import os
        env = dict(os.environ, KODIELEC_ROOT=str(root / "kodi"),
                   SDK_ROOT=str(root / "persistent"), HOST_PYTHON="/usr/bin/python3")
        env.pop("SDK_TOOLCHAIN", None)
        env.pop("SDK_CROSS_BIN", None)
        return subprocess.run(["/bin/bash", "-euc", command, "_", str(SDK / "env.sh"), *map(str, args)],
                              env=env, text=True, capture_output=True, check=True)

    def test_isolate_host_even_when_legacy_path_and_python_variables_inherited(self):
        with tempfile.TemporaryDirectory() as work:
            root = self.fake_sdk(work)
            result = self.run_shell('''
source "$1"
poison="$KODIELEC_ROOT/build.CoreELEC-Amlogic-ne.aarch64-21/toolchain/bin"
export PATH="$poison:$PATH" PYTHONHOME="$poison" PYTHONPATH="$poison"
hash python3
sdk_env ng-native
test "$(command -v python3)" = /usr/bin/python3
test "$(command -v git)" = /usr/bin/git
test "$(command -v readelf)" = /usr/bin/readelf
test -z "${PYTHONHOME+x}${PYTHONPATH+x}"
test "$HOST_PYTHON" = /usr/bin/python3
test "$("$CC" -dumpmachine)" = aarch64-libreelec-linux-gnu
test "$R18_SECCOMP_PREFIX" = "$SDK_ROOT/ng-native/libseccomp/stage/usr"
test "$PATH" = /usr/bin:/bin:/usr/sbin:/sbin
sdk_run_host /bin/bash -euc 'test -z "${CC+x}${CXX+x}${LD+x}${PKG_CONFIG_SYSROOT_DIR+x}"; test "$(command -v python3)" = /usr/bin/python3'
test "$("$CC" -dumpmachine)" = aarch64-libreelec-linux-gnu
sdk_env ng
test "$("$CC" -dumpmachine)" = armv8a-libreelec-linux-gnueabihf
test -z "${R18_SECCOMP_PREFIX+x}${NATIVE_PRIVATE_LIB+x}"
sdk_env ne
test "$("$CC" -dumpmachine)" = aarch64-libreelec-linux-gnu
test "$PATH" = /usr/bin:/bin:/usr/sbin:/sbin
echo ISOLATION_PASS
''', root)
            self.assertIn("ISOLATION_PASS", result.stdout)

    def test_preflight_rejects_cross_python_and_missing_pillow(self):
        with tempfile.TemporaryDirectory() as work:
            root = self.fake_sdk(work)
            bad = root / "host-without-pillow"
            bad.write_text("#!/bin/sh\nexit 1\n")
            bad.chmod(0o755)
            result = self.run_shell('''
source "$1"
sdk_env ng-native
HOST_PYTHON="$SDK_CROSS_BIN/python3"
if sdk_host_python; then exit 10; fi
HOST_PYTHON="$2"
if sdk_host_python; then exit 11; fi
echo PREFLIGHT_REJECTED
''', root, bad)
            self.assertIn("PREFLIGHT_REJECTED", result.stdout)
            self.assertIn("points into", result.stderr)
            self.assertIn("Host Python/Pillow unavailable", result.stderr)

    def test_export_native_initializes_selected_environment_in_clean_shell(self):
        import shutil
        with tempfile.TemporaryDirectory() as work:
            root = self.fake_sdk(work)
            recipes = root / "recipes"
            recipes.mkdir()
            for name in ("env.sh", "export-native.sh", "native-sources.sha256", "evidence.json"):
                shutil.copyfile(SDK / name, recipes / name)
            # Replace only the validator in the fixture; real validator checks
            # the real archive and libc hashes on Ubuntu.
            (recipes / "validate-native.sh").write_text('''#!/bin/bash
set -eu
test "$1" = --selected
test "$("$CC" -dumpmachine)" = aarch64-libreelec-linux-gnu
test "$(command -v python3)" = /usr/bin/python3
test -f "$NATIVE_PRIVATE_LIB/libc.a"
test -f "$R18_SECCOMP_PREFIX/lib/libseccomp.a"
''')
            persistent = root / "persistent"
            for name in ("ng-native/libseccomp/stage/usr/lib/libseccomp.a",
                         "ng-native/glibc/sysroot/usr/lib64/libc.a",
                         "sources/glibc-44f757a6364a546359809d48c76b3debd26e77d4.tar.gz",
                         "sources/libseccomp-2.6.2.tar.gz"):
                path = persistent / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            out = root / "export"
            result = self.run_shell('''
unset CC R18_SECCOMP_PREFIX NATIVE_PRIVATE_LIB
export PATH="$KODIELEC_ROOT/build.CoreELEC-Amlogic-ng.arm-21/toolchain/bin:$PATH"
/bin/bash "$2/export-native.sh" "$3"
''', root, recipes, out)
            self.assertIn("SDK_EXPORT=", result.stdout)
            subprocess.run(["/usr/bin/sha256sum", "-c", "SHA256SUMS"], cwd=out, check=True,
                           stdout=subprocess.PIPE)
            self.assertIn("aarch64-libreelec-linux-gnu", (out / "build-provenance.txt").read_text())

    def test_candidate_uses_host_python_for_both_architectures_and_regression(self):
        script = (ROOT / "tools/prepare-r26-n23-e3-b.sh").read_text()
        self.assertIn('sdk_require_packaging', script)
        self.assertLess(script.index('sdk_require_packaging'), script.index('mkdir -p "$OUT"'))
        self.assertIn('sdk_run_host "$HOST_PYTHON" -m unittest', script)
        self.assertIn('sdk_run_host "$HOST_PYTHON" tools/repackage-r29.py ng', script)
        self.assertIn('sdk_run_host "$HOST_PYTHON" tools/repackage-r29.py ne', script)
