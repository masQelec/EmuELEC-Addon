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
