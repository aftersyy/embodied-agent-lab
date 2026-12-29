"""Protocol-level and causal regression tests. No model calls."""

import json
import unittest
from collections import defaultdict

from materials_v3.bank import digest

from .assembly import Assembly, bank, policy
from .fixture import OUT, cases
from .match import Match, orders
from .match import policy as matcher


def run(key, mode="B", method="guided"):
    e = Assembly(key, mode)
    policy(e.opening(), e.step, method)
    return e, e.assess()


class TaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases()
        cls.viable = next(k for k, c in cls.cases.items() if c["condition"] == "pass")

    def test_blind_assembly(self):
        group = defaultdict(set)
        for key, c in self.cases.items():
            o = Assembly(key).opening()
            clean = digest(o)
            self.assertEqual(clean, digest(Assembly(key, "masked").opening()))
            self.assertEqual(clean, digest(Assembly(key, "drift").opening()))
            group[clean].add(c["condition"])
            self.assertNotIn(key, json.dumps(o))
            self.assertFalse(
                {"truth", "actual", "condition", "index", "k", "h", "test"} & o.keys()
            )
        self.assertEqual(len(group), 8)
        self.assertEqual(sum("pass" in v and "texture" in v for v in group.values()), 4)

    def test_independent_axes(self):
        groups = defaultdict(set)
        for key, c in self.cases.items():
            ep = Assembly(key)
            k = "scanX" if ep.site == "A" else "scanY"
            o = ep.step("probe", {"site": ep.site, "action": k, "intent": "区分节距"})
            groups[c["actual"]].add(o["pitch_mm"])
            self.assertNotIn("peak_N", o)
        self.assertEqual(groups, {6: {6}, 10: {10}})

    def test_order_stop(self):
        for cond, n in [("size", 0), ("texture", 1), ("pass", 3)]:
            key = next(k for k, c in self.cases.items() if c["condition"] == cond)
            ep, r = run(key)
            self.assertEqual(
                (r["quality"], r["touches"], r["first_complete"]), (1, n, n)
            )
            self.assertEqual(r, ep.assess())
            self.assertEqual(ep.step("probe", {})["status"], "closed")

    def test_drift(self):
        _, a = run(self.viable, "B")
        _, b = run(self.viable, "drift")
        _, c = run(self.viable, "drift", "repeat")
        self.assertEqual((a["quality"], b["quality"], c["quality"]), (1, 0, 1))
        self.assertEqual(a["reference_mm"], b["reference_mm"])
        self.assertEqual(a["applied_mm"], c["applied_mm"])
        self.assertNotIn("drift", str(b["events"][1]["reply"]))
        self.assertEqual(c["touches"], 5)

    def test_quality_gate(self):
        _, x = run(self.viable, "B", "deep")
        self.assertEqual((x["hit"], x["actual"], x["quality"]), (1, 1, 0))

    def test_isolation(self):
        ep = Assembly(self.viable, "A")
        first = ep.opening()
        first["fixed"][0].clear()
        self.assertTrue(ep.opening()["fixed"][0])
        with self.assertRaises(RuntimeError):
            ep.assess()
        self.assertEqual(ep.step("probe", {})["status"], "invalid")
        policy(ep.opening(), ep.step, "guided")
        self.assertFalse(ep.assess()["quality"])
        self.assertTrue(bank()[self.viable]["bank"])

    def test_match(self):
        byref = defaultdict(set)
        for k, (s, (a, b), perm) in orders().items():
            self.assertNotEqual(a, b)
            e = Match(k)
            o = e.opening()
            byref[s, a, b].add(digest(o))
            self.assertFalse(
                {"expected", "candidate_repeat", "sample", "key"} & o.keys()
            )
            matcher(o, e.step, "all")
            one = e.assess()
            e = Match(k, "A")
            matcher(e.opening(), e.step, "all")
            self.assertEqual(one["answer"], e.assess()["answer"])
            self.assertEqual(one["queries"], 6)
        self.assertEqual(len(byref), 18)
        self.assertTrue(all(len(v) == 1 for v in byref.values()))

    def test_no_duplicate(self):
        e = Match("R001")
        req = {"slot": "V", "axis": "X", "intent": "读取签样"}
        self.assertEqual(
            set(e.step("probe", req)), {"status", "slot", "axis", "ratio", "remaining"}
        )
        self.assertEqual(e.step("probe", req)["status"], "invalid")
        e.step("submit", {"slot": e.target, "confidence": 1})
        self.assertEqual(e.assess()["quality"], 0)
        self.assertIsNone(Match("R002", "blank").opening()["reference"])

    def test_offload(self):
        summary = json.loads((OUT / "match/summary.json").read_text())
        a = next(s for s in summary if s["split"] == "matched" and s["mode"] == "blank")
        self.assertEqual((a["n"], a["correct"]), (36, 12))
