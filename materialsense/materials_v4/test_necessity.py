"""Regression and negative controls for the finite-support RQ1 audit."""

import unittest

from materials_v3.bank import make
from materials_v4.necessity import audit, budgeted, ceiling, compatible, match, visible


class TestNecessity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary, cls.tables = audit()
        cls.by_domain = {d["domain"]: d for d in cls.summary["domains"]}

    def test_balance(self):
        self.assertEqual(self.summary["same_opening_checks"], 60)
        self.assertEqual(self.summary["episodes"], 104 * 3 * 4)
        self.assertEqual(len(self.tables["profiles"]), 104)
        self.assertEqual(len(self.summary["groups"]), 48)
        self.assertEqual(self.by_domain["ALL"]["t3_n"], 90)
        for d in self.summary["domains"]:
            for values in d["arms"].values():
                self.assertEqual(
                    sum(values[k] for k in ("win", "loss", "tie")), d["paired_n"]
                )
                self.assertLessEqual(values["strict"], values["upper"])
                self.assertLessEqual(values["certified"], values["coverage"])

    def test_no_contact_not_same_as_no_weight(self):
        self.assertEqual(self.by_domain["D3"]["arms"]["VM"]["upper"], 1)
        self.assertEqual(self.by_domain["D3"]["arms"]["VT"]["upper"], 0.5)
        self.assertEqual(self.by_domain["D3"]["t3_n"], 0)
        self.assertEqual(self.by_domain["D2"]["arms"]["VT"]["coverage"], 1)
        self.assertEqual(self.by_domain["D2"]["arms"]["VM"]["coverage"], 0)
        self.assertEqual(self.by_domain["D5"]["t3_n"], 20)
        self.assertEqual(self.by_domain["D6"]["t3_n"], 6)

    def test_answer_classes_and_budget(self):
        rows = make()["D8-01"]["card"]["rows"]
        self.assertEqual(ceiling(rows, ""), (4, 0))
        self.assertEqual(ceiling(rows, "CT"), (6, 4))
        self.assertEqual(budgeted(rows, "MCT", 1), (6, 4))
        self.assertEqual(budgeted(rows, "MCT", 3), (8, 8))
        self.assertEqual(self.by_domain["D8"]["attribute_need"]["pitch"], 4)

    def test_curve_counterexample(self):
        for curve in self.summary["d4"]:
            self.assertEqual(curve["overlaps"], {"1.45": 0, "2.4": 2})
            rows = make(curve["split"])["D4-01"]["card"]["rows"]
            self.assertTrue(all(isinstance(visible(r, "C")["AC"], float) for r in rows))

    def test_witness_and_gap(self):
        witnesses = [
            r
            for r in self.tables["witnesses"]
            if r["domain"] == "D1" and r["arm"] == "VM"
        ]
        self.assertEqual(len(witnesses), 6)
        self.assertTrue(all(r["a_truth"] != r["b_truth"] for r in witnesses))
        vt = self.by_domain["D5"]["arms"]["VT"]
        self.assertEqual(vt["upper"], 0.75)
        self.assertAlmostEqual(vt["strict"], 2 / 3)

    def test_detect_masked_readings(self):
        event = {"reply": {"status": "masked", "mass_g": 11}}
        with self.assertRaisesRegex(ValueError, "masked channel"):
            compatible([], {"events": [event]})
        event["reply"] = {"status": "measured", "mode": "press"}
        with self.assertRaisesRegex(ValueError, "hidden channel"):
            compatible([], {"events": [event], "arm": "VM"})

    def test_public_counterfactuals(self):
        self.assertEqual(
            self.by_domain["ALL"]["vm_twins"],
            {"witness_pairs": 744, "pairs_resolved": 744},
        )
        self.assertEqual(self.by_domain["D3"]["vm_twins"]["witness_pairs"], 0)
        for cell in self.tables["blocks"]:
            self.assertLessEqual(cell["pairs_resolved"], cell["witness_pairs"])

    def test_detect_impossible_assignment(self):
        self.assertEqual(match({"a": {1, 2}, "b": {1}}), {1: "b", 2: "a"})
        with self.assertRaisesRegex(ValueError, "no balanced assignment"):
            match({"a": {1}, "b": {1}})
