"""Exercise the blind interface without the network or a model."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from agent.game import Episode


class TestBlind(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "run"
        self.e = Episode(self.path, [3, 2, 1, 5, 4, 0])
        self.action = {"sample": "A", "finger": "index", "force_N": 1.5}

    def test_reject_unknown_and_unbounded_input(self):
        invalid = [
            ("read_file", {}),
            ("observe", {"file": "bench.xml"}),
            ("submit", {"sample": "Z"}),
            ("press", {**self.action, "path": "output"}),
            ("slide", {**self.action, "force_N": True}),
            ("press", {**self.action, "force_N": 1.8}),
            ("slide", {**self.action, "finger": "invalid"}),
        ]
        for name, args in invalid:
            self.assertEqual(
                self.e.call(name, args), {"status": "invalid_action", "remaining": 12}
            )
        self.assertEqual(self.e.call("observe", {})["measurements"], [])

    def test_physical_shuffle_and_observation_filter(self):
        result = self.e.call("press", self.action)
        self.assertAlmostEqual(result["compression_mm"], 3, delta=0.05)
        self.assertEqual(
            set(result),
            {
                "step",
                "action",
                "sample",
                "finger",
                "force_N",
                "status",
                "remaining",
                "hold_N",
                "compression_mm",
            },
        )
        slide = self.e.call("slide", self.action)
        self.assertAlmostEqual(slide["slide_tangent_N"], 1.05, delta=0.04)
        self.assertEqual(
            set(slide) - set(result), {"slide_mm", "slide_normal_N", "slide_tangent_N"}
        )
        public = self.e.call("observe", {})
        for word in [
            "private.json",
            "grade",
            "order",
            "answer",
            "stiffness",
            "friction",
            "ratio",
            "bench.xml",
            "correct",
            "file_path",
        ]:
            self.assertNotIn('"' + word + '"', json.dumps(public))
        # Same physical slot, changed material. Identical inputs should now give different compression.
        other = Episode(self.path.parent / "different", [5, 2, 1, 3, 4, 0])
        self.assertAlmostEqual(
            other.call("press", self.action)["compression_mm"], 0.75, delta=0.05
        )
        self.assertAlmostEqual(
            self.e.call("press", self.action)["compression_mm"], 3, delta=0.05
        )

    def test_budget_submission_and_restart(self):
        for i in range(4):
            self.assertEqual(self.e.call("slide", self.action)["remaining"], 9 - 3 * i)
        self.assertEqual(
            self.e.call("press", self.action), {"status": "over_budget", "remaining": 0}
        )
        receipt = self.e.call("submit", {"sample": "D"})
        self.assertEqual(
            receipt, {"status": "sealed", "submitted": "D", "remaining": 0}
        )
        self.assertFalse(json.loads((self.path / "grade.json").read_text())["correct"])
        for name, args in [
            ("submit", {"sample": "A"}),
            ("observe", {}),
            ("press", self.action),
        ]:
            self.assertEqual(self.e.call(name, args), {"status": "closed"})
        with self.assertRaises(FileExistsError):
            Episode(self.path)

    def test_paired_layout(self):
        other = Episode(self.path.parent / "other", self.e.order)
        for mode in ("press", "slide"):
            self.assertEqual(
                self.e.call(mode, self.action), other.call(mode, self.action)
            )
        self.e.call("submit", {"sample": "A"})
        self.assertTrue(json.loads((self.path / "grade.json").read_text())["correct"])


if __name__ == "__main__":
    unittest.main()
