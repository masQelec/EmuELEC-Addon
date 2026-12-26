"""Sampler arithmetic and admission tests; no device access."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

SPEC = importlib.util.spec_from_file_location("sample_n64", Path(__file__).resolve().parents[1] / "tools/sample-n64.py")
sampler = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sampler)


def stat_line(pid=42, name="render (worker)", ticks=100, start=900):
    # Fields 3 through 24 inclusive, including a space and ')' in comm.
    fields = ["S"] + ["0"] * 21
    fields[11] = str(ticks)
    fields[19] = str(start)
    fields[21] = "256"
    return f"{pid} ({name}) " + " ".join(fields)


class SamplerTests(unittest.TestCase):
    def test_stat_parsing_and_cpu_guest_exclusion(self):
        row = sampler.stat_row(stat_line())
        self.assertEqual(row, {"pid": 42, "name": "render (worker)", "ticks": 100,
                               "start": 900, "rss_pages": 256})
        self.assertEqual(sampler.cpu_rows("cpu0 10 2 3 20 1 4 5 6 8 9\nintr 3"),
                         {"cpu0": (51, 21)})
        self.assertIsNone(sampler.stat_row("broken"))

    def test_only_admitted_process_with_loaded_n64_core(self):
        with TemporaryDirectory() as work:
            proc = Path(work)
            game = proc / "42"
            game.mkdir()
            (game / "comm").write_text("retroarch")
            (game / "cgroup").write_text("0::/system.slice/masqelec-retro-game.service")
            (game / "cmdline").write_text("retroarch\0-L\0/cores/" + sampler.CORE + "\0")
            (game / "stat").write_text(stat_line(name="retroarch"))
            (game / "maps").write_text("000-001 r-xp 0 0:0 1 /cores/other.so")
            with self.assertRaises(RuntimeError):
                sampler.emulator(proc)
            (game / "maps").write_text("000-001 r-xp 0 0:0 1 /cores/" + sampler.CORE)
            self.assertEqual(sampler.emulator(proc), (game, 900))
            (game / "cgroup").write_text("0::/system.slice/unrelated.service")
            with self.assertRaises(RuntimeError):
                sampler.emulator(proc)

    def test_seed_snapshot_allowlist_and_no_symlink(self):
        with TemporaryDirectory() as work:
            proc = Path(work)
            cwd = proc / "cwd"
            cwd.mkdir()
            path = cwd / "retroarch-core-options.cfg"
            path.write_text('mupen64plus-ThreadedRenderer = "True"\nprivate = "ignored"\n')
            self.assertEqual(sampler.options_snapshot(proc), {"mupen64plus-ThreadedRenderer": "True"})
            target = cwd / "other"
            path.rename(target)
            path.symlink_to(target)
            self.assertEqual(sampler.options_snapshot(proc), {})

    def test_multi_cpu_accounting_and_tid_reuse(self):
        def sample(t, ticks, total, idle, worker_start, worker_ticks):
            return {"time": t, "process": sampler.stat_row(stat_line(ticks=ticks)),
                    "threads": {42: sampler.stat_row(stat_line(ticks=ticks//2)),
                                43: sampler.stat_row(stat_line(pid=43, start=worker_start,
                                                             ticks=worker_ticks))},
                    "cpu": {"cpu0": (total, idle)},
                    "sensors": {"gpu_raw": {}, "thermal_raw": {}, "cpu_khz": {}}}
        before = sample(10, 100, 100, 20, 2, 60)
        after = sample(11, 250, 200, 30, 3, 5)
        row = sampler.interval(before, after, 100, 4096)
        self.assertEqual(row["cpu_pct_one_core"], 150)
        self.assertEqual(row["rss_mib"], 1)
        self.assertEqual(row["system_cpu_busy_pct"], {"cpu0": 90})
        self.assertEqual([x["tid"] for x in row["threads"]], [42])
        result = sampler.summarize([row])
        self.assertEqual(result["cpu_pct_one_core"]["mean"], 150)
        self.assertEqual(result["hot_threads"][0]["mean"], 75)
        self.assertEqual(result["gpu_raw_observed"], {})

    def test_reject_process_reuse_and_missing_sensors(self):
        with TemporaryDirectory() as work:
            self.assertEqual(sampler.sensors(Path(work)),
                             {"cpu_khz": {}, "thermal_raw": {}, "gpu_raw": {}})
        before = {"time": 1, "process": {"start": 123}}
        after = {"time": 2, "process": {"start": 124}}
        with self.assertRaises(RuntimeError):
            sampler.interval(before, after, 100, 4096)


if __name__ == "__main__":
    unittest.main()
