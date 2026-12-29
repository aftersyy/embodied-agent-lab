"""Tests of the live simulator and exported control trials."""

import csv
import gzip
import json
import unittest

from .tempo import CASES, DEST, FAULTS, MODES, TempoEnv, aggregate, digest, reference


class TempoTests(unittest.TestCase):
    def test_observations_do_not_leak_or_mutate(self):
        env = TempoEnv(mode="none")
        with self.assertRaises(RuntimeError):
            env.assess()
        view = env.opening()
        self.assertNotIn("fingers_N", view["observation"])
        view["tools"].clear()
        self.assertTrue(env.opening()["tools"])
        r = env.step("advance", {"delta_mm": 0})
        self.assertEqual(set(r), {"time_ms", "busy_ms", "offset_mm", "status"})
        self.assertEqual(r["time_ms"], 20)
        self.assertAlmostEqual(env._a.d.time - env._origin, 2.270)
        self.assertEqual(len(env._ticks), 4)

    def test_busy_format_and_terminal_errors(self):
        for wrong in (
            {"delta_mm": 1},
            {"delta_mm": False},
            {"delta_mm": 0, "extra": "x"},
        ):
            env = TempoEnv()
            env.step("advance", {"delta_mm": -1})
            r = env.step("advance", wrong)
            self.assertEqual(r["status"], "invalid")
            self.assertFalse(env.assess()["success"])
            self.assertFalse(env.assess()["loose_injected"])
            self.assertEqual(env.step("advance", {"delta_mm": 0})["status"], "closed")
        env = TempoEnv(fault="clean")
        for _ in range(55):
            env.step("advance", {"delta_mm": 0})
        self.assertEqual(env.step("advance", {"delta_mm": 1})["status"], "invalid")

    def test_stale_readings_use_history(self):
        env = TempoEnv(mode="stream40")
        reference(env.opening(), env.step)
        for s in env._steps[1:]:
            o = s["observation"]
            if o["time_ms"] <= 40:
                self.assertNotIn("sample_ms", o)
            else:
                self.assertEqual(o["time_ms"] - o["sample_ms"], 40)
                self.assertEqual(o["fingers_N"], env._history[o["sample_ms"]])
        m = env.assess()
        self.assertEqual(m["loose_response_ms"], 40)
        self.assertTrue(m["stopped"])
        self.assertFalse(m["return_injected"])
        self.assertIsNone(m["return_trigger_ms"])
        self.assertGreater(m["peak_N"], m["cap_N"])
        t = env._a.d.time
        self.assertTrue(env.step("advance", {"delta_mm": 0})["done"])
        self.assertEqual(env._a.d.time, t)

    def test_pair_identical_until_rebound(self):
        stable = TempoEnv(fault="early")
        bounce = TempoEnv(fault="early_return")
        masked = TempoEnv(fault="early_return", mode="first")
        self.assertEqual(stable.opening(), bounce.opening())
        for env in (stable, bounce, masked):
            reference(env.opening(), env.step)
        self.assertEqual(stable._ticks[:136], bounce._ticks[:136])
        self.assertEqual(stable._changes, [(360, -1)])
        self.assertEqual(bounce._changes, [(360, -1), (760, 1)])
        self.assertEqual(masked._changes, [(360, -1)])
        self.assertTrue(
            all(
                "fingers_N" not in s["observation"]
                for s in masked._steps
                if s["observation"]["time_ms"] > 360
            )
        )
        self.assertEqual(masked._ticks[:152], bounce._ticks[:152])
        self.assertTrue(bounce.assess()["success"])
        self.assertFalse(masked.assess()["success"])
        self.assertEqual(bounce.assess()["return_recovered_ms"], 140)
        self.assertIsNone(masked.assess()["return_recovered_ms"])

    def test_archive_denominators(self):
        if not (DEST / "summary.json").exists():
            self.skipTest("generate using python -m materials_v4.tempo")
        d = json.loads((DEST / "episodes.json").read_text())
        r = json.loads((DEST / "summary.json").read_text())
        self.assertEqual(len(d), len(CASES) * len(FAULTS) * len(MODES))
        self.assertEqual(r["step_count"], sum(len(e["steps"]) for e in d.values()))
        for m in r["rows"]:
            group = [
                e["metrics"]
                for e in d.values()
                if e["metrics"]["mode"] == m["mode"]
                and e["metrics"]["fault"] != "clean"
            ]
            self.assertEqual(aggregate(group), m["disturbed"])
        for e in d.values():
            self.assertEqual(e["metrics"]["opening"], digest(e["start"]))
        with gzip.open(DEST / "lift.csv.gz", "rt") as f:
            self.assertEqual(
                sum(1 for _ in csv.DictReader(f)),
                sum(e["metrics"]["lift_window_ms"] // 5 for e in d.values()),
            )


if __name__ == "__main__":
    unittest.main()
