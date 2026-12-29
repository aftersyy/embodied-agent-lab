"""No model, no network. Adversarial tests for the application boundary and scoring."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from material_bench.challenge import SIGNATURES, bounds, cases, score
from material_bench.driver import Trial
from material_bench.grade import aggregate, grade, ok_answer
from material_bench.spec import make_cases, public


def submit(answer):
    return dict(
        tool="submit",
        args={"answer": answer, "confidence": 0.8},
        cost=0,
        reply={"status": "sealed"},
    )


def slide(site, value=0.6):
    return dict(
        tool="slide",
        args={"site": site},
        cost=3,
        reply={"status": "measured", "normal_N": 1.5, "tangent_N": value * 1.5},
    )


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.cases = {c["id"]: c for c in make_cases()}
        self.c = self.cases["match-01"]
        self.r = dict(
            mode="slide", answer="C", floor=6, readings={}, required=["A", "C"]
        )

    def test_counterfactuals_do_not_label_prompts(self):
        self.assertEqual(30, len(self.cases))
        self.assertEqual(
            1,
            len(
                {
                    public(self.cases[f"{k}-0{i}"])
                    for i in (1, 2, 3)
                    for k in ("match", "repeat")
                }
            ),
        )
        for c in self.cases.values():
            self.assertNotIn(c["id"], public(c))
            for field in [
                "layout",
                "drop_at",
                "tracks",
                "holdout",
                "required",
                "marks",
                "stiffness",
                "friction",
            ]:
                self.assertNotIn(field, public(c))
        for family in ("wrist", "design"):
            self.assertEqual(
                len({public(c) for c in cases() if c["family"] == family}), 1
            )

    def test_wrong_missing_and_invalid(self):
        self.assertEqual(grade(self.c, self.r, [])["score"], 0)
        self.assertEqual(grade(self.c, self.r, [submit("C")])["score"], 70)
        self.assertEqual(grade(self.c, self.r, [slide("A"), submit("C")])["score"], 80)
        self.assertEqual(
            grade(self.c, self.r, [slide("A"), slide("C"), submit("D")])["score"], 20
        )
        bad = dict(tool="press", args={}, reply=dict(status="over_budget"))
        self.assertEqual(
            grade(self.c, self.r, [bad, slide("A"), slide("C"), submit("C")])["score"],
            90,
        )

    def test_reject_requires_both(self):
        ref = {**self.r, "required": ["A", "C", "D"], "floor": 9, "answer": "NONE"}
        a = [slide("A"), slide("C")]
        self.assertEqual(grade(self.c, ref, a + [submit("NONE")])["missing"], ["D"])
        self.assertEqual(
            grade(self.c, ref, a + [slide("D"), submit("NONE")])["score"], 100
        )

    def test_drop_still_costs_but_no_leak(self):
        with tempfile.TemporaryDirectory() as temp:
            t = Trial(Path(temp), dict(case=self.cases["recover-01"], ref=self.r), None)
            t.robot = Mock(
                return_value=(
                    {
                        "tangent_N": 0.711,
                        "normal_N": 1.5,
                        "compression_mm": 1.2,
                        "hold_N": 1.5,
                    },
                    [],
                )
            )
            t.steps.append({})
            (t.path / "01.jpg").write_bytes(b"placeholder")
            o = t.call("slide", site=next(iter(t.case["sites"])))
            self.assertIsNone(o["tangent_N"])
            self.assertEqual(o["remaining"], 9)
            self.assertNotIn(".711", json.dumps(t.call("observe")))
            t.left = 1
            self.assertEqual(t.call("slide", site="A")["status"], "over_budget")
            self.assertEqual(t.robot.call_count, 1)
            t.call("submit", answer="A", confidence=0.7)
            self.assertEqual(
                t.call("submit", answer="B", confidence=1)["status"], "closed"
            )

    def test_held_out_tolerance(self):
        self.assertTrue(ok_answer("predict", "1.08", 1))
        for answer in ("1.09", "nan", "inf", "-inf", "", None, "1.00 mm"):
            self.assertFalse(ok_answer("predict", answer, 1))

    def test_primary_weighting(self):
        rows = [
            dict(family=fam, steps=[], grade=grade(self.c, self.r, seq))
            for fam, seq in [
                ("match", [slide("A"), slide("C"), submit("C")]),
                ("sort", []),
                ("sort", []),
                ("repeat", []),
                ("wrist", []),
            ]
        ]
        self.assertEqual(aggregate(rows)["score"], 50)

    def test_adaptive_oracle(self):
        b = bounds()
        self.assertEqual(b["first"], ["C"])
        self.assertEqual(b["second"], {"0": ["D"], "1": ["B"]})
        self.assertEqual(len(b["fixed"]), 20)
        self.assertEqual(max(b["fixed"].values()), 7)
        for name, code in SIGNATURES.items():
            a = "C" + ("D" if code[2] == "0" else "B")
            a += (
                ("A" if code[3] == "1" else "B")
                if a == "CD"
                else ("A" if code[1] == "0" else "D")
            )
            records = [
                slide(site, 0.65 if code["ABCDEF".index(site)] == "1" else 0.36)
                for site in a
            ]
            ref = {**self.r, "answer": name, "floor": 9, "required": []}
            val = score({"family": "design"}, ref, records + [submit(name)])
            self.assertTrue(val["robust"])
            self.assertEqual(val["score"], 100)
            guess = score({"family": "design"}, ref, records[:1] + [submit(name)])
            self.assertFalse(guess["identified"])
            self.assertLess(guess["score"], 90)


if __name__ == "__main__":
    unittest.main()
