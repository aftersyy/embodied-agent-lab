"""Verify a few policies with analytically known opportunity costs."""

import unittest
from collections import defaultdict

from .analysis import oracle, score_steps
from .bank import LEVELS, make
from .core import Episode
from .probe import encode, one


class Scoring(unittest.TestCase):
    def test_d8(self):
        c = make()["D8-01"]
        self.assertEqual(c["truth"], "P")
        b, a = oracle(c["card"])
        s = tuple(range(8))
        self.assertEqual(b(s, 3), (1.0, 1.75))
        self.assertEqual(a(s, 3, "AM"), (1.0, 2.25))
        g = one(("dev", c, "L1", "VMT", "goal"))
        v = one(("dev", c, "L1", "VMT", "adaptive"))
        for r, cost in [(g, 0), (v, 0.5)]:
            t = score_steps(r, c["card"])
            self.assertEqual(t[1]["extra_expected"], cost)
            self.assertEqual(t[1]["opportunity_score"], 100)
            self.assertAlmostEqual(sum(i["gain_bits"] for i in t), 1.75)
            self.assertEqual(r["certified"], 1)

    def test_d5_no_budget(self):
        c = make()["D51-02"]
        r = one(("dev", c, "L1", "VMT", "fixed"))
        d = score_steps(r, c["card"])
        self.assertEqual(d[2]["opportunity_score"], 0)
        self.assertIsNone(d[-1]["opportunity_score"])
        self.assertEqual(r["certified"], 0)

    def test_blocked(self):
        c = make()["D8-01"]
        r = one(("dev", c, "L1", "V", "adaptive"))
        self.assertTrue(
            all(s["opportunity_score"] is None for s in score_steps(r, c["card"]))
        )

    def test_no_indirect_weighing_in_normal_d3(self):
        for split in ("dev", "transfer"):
            groups = defaultdict(list)
            for c in make(split).values():
                if c["card"]["domain"] == "D3":
                    groups[c["block"]].append(c)
            for l in LEVELS:
                for pair in groups.values():
                    samples = []
                    for case in pair:
                        ep = Episode(case, l, "VT", split)
                        ep.step("prior", {"answer": "W", "confidence": 0.5})
                        receipts = []
                        for k in ("AC", "AT"):
                            name, a = encode(ep.card, k, l, ep.command)
                            o = ep.step(
                                name,
                                dict(
                                    **a,
                                    guess="W",
                                    confidence=0.5,
                                    intent="接触通道检查",
                                ),
                            )
                            self.assertEqual(o["status"], "measured")
                            receipts.append(o)
                        samples.append(receipts)
                    self.assertEqual(samples[0], samples[1], (split, l, case["block"]))
