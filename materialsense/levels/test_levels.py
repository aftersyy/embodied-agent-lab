"""Tests only use local fixtures. No calls to an inference service."""

import json
import tempfile
import unittest
from pathlib import Path

from levels.l3 import Controller
from levels.report import build
from levels.run import next_attempt, passed
from material_bench.spec import make_cases


class Tests(unittest.TestCase):
    def test_retry_scoring_and_cost(self):
        for target in (1, 2, 3, 0):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                key = "sort-01"
                pair = dict(case=make_cases()[0])
                (root / "private.json").write_text(json.dumps(dict(trials={key: pair})))
                task = root / "L1" / key
                count = target or 3
                for k in range(1, count + 1):
                    self.assertEqual(next_attempt(task), k)
                    path = task / str(k)
                    path.mkdir(parents=True)
                    g = dict(
                        correct=k == target,
                        invalid=0,
                        missing=[],
                        submitted="ACD",
                        expected="ACD",
                    )
                    record = dict(
                        status="done",
                        started="2000-01-01",
                        duration=2.25,
                        grade=g,
                        config={},
                        steps=[],
                        message="",
                        runtime=dict(
                            tokens=dict(
                                inputTokens=15,
                                cachedInputTokens=9,
                                outputTokens=5,
                                totalTokens=20,
                            )
                        ),
                    )
                    (path / "trace.json").write_text(json.dumps(record))
                self.assertIsNone(next_attempt(task))
                data = build(root)["totals"][0]
                self.assertAlmostEqual(data["rate"], 100 / target if target else 0)
                self.assertEqual(data["tokens"], 20 * count)
                self.assertEqual(data["seconds"], 2.25 * count)

    def test_incomplete_or_invalid(self):
        g = dict(correct=True, missing=[], invalid=0)
        for defect in [
            dict(missing=["A"]),
            dict(invalid=1),
            dict(unsafe=True),
            dict(correct=False),
        ]:
            self.assertFalse(passed({"grade": {**g, **defect}}))
        self.assertTrue(passed({"grade": g}))

    def test_nonzero_angle_and_continuity(self):
        c = make_cases()[0]
        b = Controller()
        b.configure(c)
        b.prepare(c)

        def pose(segment):
            return b.execute(
                "drive", dict(read="state", path=[segment]), lambda row: None
            )

        u = pose([5, 5, 0, 2, 3, 500])["state"]
        v = pose([-3, -4, 0, 2, 6, 500])["state"]
        self.assertEqual(u["command"], [5, 5, 25, 2, 3])
        self.assertEqual(v["command"], [2, 1, 25, 4, 6])
        self.assertGreater(v["FFJ3_rad"], u["FFJ3_rad"])
        self.assertGreater(v["sim_s"], u["sim_s"])
        self.assertEqual(pose([0, 0, -50, 0, 0, 500])["status"], "invalid")
        self.assertEqual(b.state()["sim_s"], v["sim_s"])


if __name__ == "__main__":
    unittest.main()
