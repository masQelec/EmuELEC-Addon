"""Read-only Galaxy observer: identity and counter semantics."""
import importlib.util
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import hashlib

SPEC = importlib.util.spec_from_file_location("sample_n64", Path(__file__).resolve().parents[1] / "tools/sample-n64.py")
sampler = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sampler)
MAPPED = "/run/masqelec-native-0123456789abcdef/galaxy.aarch64"

def stat_line(pid=42, start=900):
    fields = ["S"] + ["0"] * 21
    fields[19] = str(start)
    fields[21] = "256"
    return f"{pid} (ld-linux) " + " ".join(fields)

def map_line(path=MAPPED, major=8, minor=1, inode=10):
    return f"000-001 r-xp 0 {major:x}:{minor:x} {inode} {path}"

class GalaxySampler(unittest.TestCase):
    def test_exact_projected_mapping(self):
        self.assertIsNone(sampler.galaxy_mapping(map_line("/storage/emulators/galaxy.aarch64")))
        self.assertIsNone(sampler.galaxy_mapping(map_line(MAPPED+" (deleted)")))
        self.assertEqual(sampler.galaxy_mapping(map_line()+"\n"+map_line()), (MAPPED,8,1,10))
        with self.assertRaises(RuntimeError):
            sampler.galaxy_mapping(map_line()+"\n"+map_line(inode=11))

    def test_cgroup_and_actual_inode(self):
        with TemporaryDirectory() as work:
            proc = Path(work)
            game = proc/"42"
            game.mkdir()
            (game/"cgroup").write_text("0::/system.slice/masqelec-retro-game.service\n")
            (game/"stat").write_text(stat_line())
            binary = game/"root"/MAPPED.lstrip("/")
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"synthetic executable")
            info = binary.stat()
            mapping = (MAPPED, os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)
            (game/"maps").write_text(map_line(*mapping))
            self.assertEqual(sampler.galaxy_process(proc), (game,900,mapping))
            with patch.object(sampler, "GALAXY_SHA256", hashlib.sha256(binary.read_bytes()).hexdigest()):
                self.assertEqual(sampler.galaxy_digest(game,900,mapping), sampler.GALAXY_SHA256)
                with self.assertRaises(RuntimeError):
                    sampler.galaxy_digest(game,900,(*mapping[:3],mapping[3]+1))
                binary.write_bytes(b"changed")
                with self.assertRaises(RuntimeError):
                    sampler.galaxy_digest(game,900,mapping)
            (game/"cgroup").write_text("0::/system.slice/unrelated.service\n")
            self.assertIsNone(sampler.galaxy_process(proc))

    def test_missing_and_regressing_counters(self):
        self.assertEqual(sampler.counter_delta({"read_bytes":10,"rchar":20},{"read_bytes":5,"rchar":22}),{"rchar":2})
        self.assertEqual(sampler.counters("rchar: 123\nsecret: 45\nsyscr: -1", {"rchar","syscr"}),{"rchar":123})
        self.assertIsNone(sampler.iowait_counter("cpu nothing"))
        self.assertEqual(sampler.iowait_counter("cpu 10 2 3 20 1 4 5 6 8 9"),{"total":51,"iowait":1})
        self.assertEqual(sampler.net_counters("eth0: 12 0 0 0 0 0 0 0 23 0 0 0 0 0 0 0"),{"eth0":{"rx_bytes":12,"tx_bytes":23}})

    def test_protected_snapshot_requires_all_eight_ro(self):
        with TemporaryDirectory() as work:
            proc=Path(work)
            (proc/"self").mkdir()
            (proc/"self/mountinfo").write_text("\n".join(
                f"{i} 1 0:42 / {name} ro - fuse.rclone remote: ro"
                for i,name in enumerate(sorted(sampler.PROTECTED_MOUNTS), 20)))
            with patch.object(sampler.subprocess,"run") as run:
                run.return_value.returncode=0
                run.return_value.stdout="MainPID=3363\nNRestarts=0\nActiveState=active\n"
                self.assertTrue(sampler.protected_snapshot(proc,proc)["all_eight_ro"])
                path=proc/"self/mountinfo"
                path.write_text(path.read_text().replace(" ro -"," rw -",1))
                self.assertFalse(sampler.protected_snapshot(proc,proc)["all_eight_ro"])

if __name__ == "__main__":
    unittest.main()
