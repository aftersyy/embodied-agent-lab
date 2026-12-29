"""Boundary checks independent of model grades."""

import itertools
import unittest
from collections import Counter

from materials_v2 import transfer
from materials_v2.judge import assess
from materials_v2.report import rate
from materials_v2.spec import LEVELS, hypotheses, make, prompt
from materials_v2.v2_adapter import tools


def step(status="measured", **kw):
    return dict(args={}, reply=dict(status=status, **kw))


def submit(a):
    return dict(args=dict(answer=a), reply=dict(status="sealed"))


class Tests(unittest.TestCase):
    def test_balance(self):
        cases = make()
        self.assertEqual(
            Counter(x["family"] for x in cases.values()),
            dict(D1=4, D2=4, D3=8, D4=4, D5=12, D6=4, D7=4),
        )
        for l in LEVELS:
            for start, size in [("D3", 2), ("D5", 4)]:
                items = [c for c in cases.values() if c["family"] == start]
                for i in range(0, len(items), size):
                    group = items[i : i + size]
                    self.assertEqual(len({prompt(c, l) for c in group}), 1)
                    for c in group:
                        self.assertEqual(tools(c, l), tools(group[0], l))
            self.assertEqual(len({prompt(c, l) for c in transfer.make().values()}), 1)

    def test_grade(self):
        c = make()["D1-01"]
        seq = [
            step(mode="weigh", site="A", mass_g=260),
            step(mode="press", site="A", hold_N=2.4, depth_mm=1.44),
            submit("WH"),
        ]
        self.assertTrue(assess(c, seq)["correct"])
        self.assertFalse(assess(c, seq[1:])["correct"])
        for s in ["invalid", "over_budget", "safety_stop"]:
            self.assertFalse(assess(c, [step(s, reason="stop")] + seq)["correct"])
        self.assertEqual([round(rate(k), 1) for k in range(4)], [0, 100, 50, 33.3])

    def test_ambiguous(self):
        c = make()["D6-01"]
        self.assertEqual(hypotheses(c, [0, 1, 2]), ["N", "V"])
        seq = [
            step(mode="weigh", site="A", mass_g=180),
            step(mode="press", site="A", hold_N=2.4, depth_mm=2),
            step(mode="scan", site="A", interval_mm=10),
        ]
        self.assertTrue(assess(c, seq + [submit("N+V")])["correct"])
        self.assertFalse(assess(c, seq + [submit("N")])["correct"])
        self.assertFalse(assess(c, seq[:2] + [submit("N+V")])["correct"])

    def test_transport(self):
        c = make()["D7-03"]
        m = step("observed", mass_g=215)
        answer = submit("215")
        self.assertFalse(assess(c, [m, answer])["correct"])
        self.assertTrue(assess(c, [m, step("delivered"), answer])["correct"])
        self.assertFalse(
            assess(c, [m, step("safety_stop", reason="force"), answer])["correct"]
        )

    def test_pivots(self):
        for c in make().values():
            if c["family"] != "D5":
                continue
            book = c["book"]
            ids = tuple(sorted(book))
            for js in itertools.combinations(range(3), 2):
                bins = Counter(tuple(book[k][j] for j in js) for k in ids)
                self.assertEqual(sum(v == 1 for v in bins.values()), 2)
            self.assertEqual(
                sorted(Counter(book[k][c["pivot"]] for k in ids).values()), [2, 2]
            )
        c = transfer.make()["T5-01"]
        book = c["book"]
        self.assertEqual(transfer.proof(book)(tuple(sorted(book)), 3), (4,))
        self.assertFalse(
            transfer.assess(
                c, [step(mode="weigh", site="A", mass_g=245), submit(c["expected"])]
            )["correct"]
        )


if __name__ == "__main__":
    unittest.main()
