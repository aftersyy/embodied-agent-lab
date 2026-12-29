"""Local D7 regression tests. Hardware and paid APIs are never used."""

import csv
import gzip
import json
import unittest
from collections import Counter
from unittest.mock import patch

from .carry import (
    CASES,
    DEST,
    FAULTS,
    SENSOR_MODES,
    CarryEnv,
    compact,
    digest,
    reference,
)


class CarryTests(unittest.TestCase):
    def test_opening_matches_available_channels(self):
        for f, p in SENSOR_MODES:
            start = CarryEnv(force=f, pose=p).opening()
            self.assertIn("末尾有260ms静置，连续读数按 feedback 提供", start["task"])
            self.assertNotIn("并返回双指力与物体相对位置", start["task"])
            self.assertEqual(start["feedback"], {"fingers_N": f, "object_xyz_mm": p})

    def test_new_engine_fields_cannot_escape(self):
        env = CarryEnv(force=False, pose=False)
        with patch(
            "materials_v3.carry.act",
            return_value={
                "status": "observed",
                "lifted": False,
                "future_ground_truth": "secret",
                "state": {"m": 123},
            },
        ):
            step = env.step({"path": [[0, 0, -40, 0, 42, 980]]})
        self.assertEqual(set(step), {"status", "lifted", "command", "remaining"})

    def test_recovery_denominators(self):
        env = CarryEnv("D7-01", "both", force=True, pose=True)
        reference(env.opening(), env.step)
        g = env.grade()
        self.assertEqual((g["grip_at"], g["shift_at"]), (2, 5))
        self.assertEqual((g["low_force_at"], g["force_recovery_steps"]), (2, 1))
        self.assertEqual((g["misalignment_at"], g["pose_recovery_steps"]), (5, 1))
        env = CarryEnv("D7-01", "both", force=False, pose=True)
        reference(env.opening(), env.step)
        g = env.grade()
        self.assertIsNone(g["force_recovery_steps"])
        self.assertIsNone(g["misalignment_at"])
        self.assertIsNone(g["pose_recovery_steps"])

    def test_masking_and_same_initial_state(self):
        public = []
        hashes = []
        for fault in FAULTS:
            env = CarryEnv("D7-02", fault, force=False, pose=True)
            initial = env.opening()
            hashes.append(env._start_hash)
            with self.assertRaises(RuntimeError):
                env.grade()
            obs1 = env.step({"path": [[0, 0, -40, 0, 42, 980]]})
            obs2 = env.step({"path": [[0, 0, 0, 0, 21.74, 750]]})
            self.assertEqual(obs1["mass_g"], 175)
            public.append(compact([initial, obs1, obs2]))
            for word in (
                "finger_J4_deg",
                'fingers_N":[',
                "state",
                "peak_N",
                "servo_path",
                "fault",
                "error_mm",
            ):
                self.assertNotIn(word, public[-1])
        self.assertEqual(len(set(hashes)), 1)
        self.assertEqual(len(set(public)), 1)

    def test_both_channels_enable_distinct_repairs(self):
        for f, p in SENSOR_MODES:
            env = CarryEnv("D7-01", "both", force=f, pose=p)
            action = reference(env.opening(), env.step)
            res = env.grade()
            self.assertEqual(res["success"], f and p)
            self.assertEqual(action["corrected_force"], f)
            self.assertEqual(action["corrected_pose"], f and p)
            self.assertLessEqual(res["motions"], 8)
            self.assertTrue(res["answer_ok"])
            for row in env._log[:-1]:
                self.assertEqual("object_xyz_mm" in row["reply"], p)
                self.assertEqual("fingers_N" in row["reply"], f)

    def test_stop_before_planned_shift(self):
        for fault in ("shift", "both"):
            with self.subTest(fault=fault):
                env = CarryEnv("D7-01", fault)
                env.step({"path": [[0, 0, -40, 0, 42, 980]]})
                stages = set()

                def tap(row, stages=stages):
                    stages.add(row["stage"])

                env._arm.emit = tap
                path = [
                    [0, 0, 0, 0, 18, 900],
                    [0, 0, 30, 0, 18, 1000],
                    [78, -23, 0, 0, 18, 1100],
                ]
                reply = env.step({"path": path})
                self.assertEqual(reply["status"], "safety_stop")
                self.assertEqual(stages, {"p1"})
                self.assertIs(env._arm.emit, tap)
                env.step({"answer": "115"})
                g = env.grade()
                self.assertIsNone(g["shift_at"])
                self.assertEqual(g["grip_at"], 2 if fault == "both" else None)

    def test_safety_stop_cannot_be_resumed(self):
        env = CarryEnv()
        env.step({"path": [[0, 0, -40, 0, 42, 980]]})
        cmd = {"path": [[0, 0, 0, 0, 18, 900]]}
        self.assertEqual(env.step(cmd)["status"], "safety_stop")
        t = env._arm.d.time
        self.assertEqual(env.step(cmd)["status"], "closed")
        self.assertEqual(t, env._arm.d.time)
        env.step({"answer": "115"})
        self.assertFalse(env.grade()["success"])
        self.assertTrue(env.grade()["stopped"])
        self.assertEqual(env.step(cmd)["status"], "closed")

    def test_budget_and_invalid_calls(self):
        env = CarryEnv()
        for k in range(8):
            z = env.step({"path": [[0, 0, 0, 0, 60, 450]]})
            self.assertEqual(z["remaining"], 7 - k)
            self.assertEqual(z["status"], "invalid")
        self.assertEqual(
            env.step({"path": [[0, 0, -40, 0, 42, 980]]})["status"], "closed"
        )
        env.step({"answer": "115"})
        self.assertFalse(env.grade()["success"])
        self.assertFalse(env.grade()["valid"])

    def test_archive_contains_complete_paired_runs(self):
        if not (DEST / "summary.json").exists():
            self.skipTest("run python -m materials_v3.carry first")
        data = json.loads((DEST / "episodes.json").read_text())
        report = json.loads((DEST / "summary.json").read_text())
        self.assertEqual(
            report["episodes"], len(CASES) * len(FAULTS) * len(SENSOR_MODES)
        )
        self.assertEqual(report["episodes"], len(data))
        self.assertEqual(
            report["step_count"], sum(len(z["steps"]) for z in data.values())
        )
        with gzip.open(DEST / "sensors.csv.gz", "rt") as fh:
            sensors = Counter((r["id"], int(r["step"])) for r in csv.DictReader(fh))
        for key in CASES:
            trials = [z for z in data.values() if z["metrics"]["key"] == key]
            self.assertEqual(len({x["metrics"]["initial"] for x in trials}), 1)
            for f, p in SENSOR_MODES:
                arms = [
                    z
                    for z in trials
                    if z["metrics"]["force"] == f and z["metrics"]["pose"] == p
                ]
                self.assertEqual(set(FAULTS), {z["metrics"]["fault"] for z in arms})
                start = CarryEnv(key, force=f, pose=p).opening()
                self.assertEqual(
                    {z["metrics"]["opening"] for z in arms}, {digest(start)}
                )
                for z in arms:
                    self.assertEqual(z["start"], start)
                    for step in z["steps"][:-1]:
                        self.assertGreater(sensors[(z["metrics"]["id"], step["i"])], 0)
            for fault in FAULTS:
                arms = [z for z in trials if z["metrics"]["fault"] == fault]
                self.assertEqual(
                    len({compact(x["steps"][1]["request"]) for x in arms}), 1
                )
                self.assertEqual(len({x["steps"][1]["peak_N"] for x in arms}), 1)
        for row in report["rows"]:
            es = [
                z["metrics"]
                for z in data.values()
                if all(z["metrics"][k] == row[k] for k in ("force", "pose", "fault"))
            ]
            self.assertEqual(len(es), row["n"])
            self.assertEqual(sum(e["success"] for e in es), row["success"])
            self.assertEqual(sum(e["stopped"] for e in es), row["stops"])


if __name__ == "__main__":
    unittest.main()
