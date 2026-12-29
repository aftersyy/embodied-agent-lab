"""Regression tests for the frozen V2 scoring exercise."""

import csv
import hashlib
import json
import unittest
from collections import Counter

from .score import AXES, BASE, DEST, LEVELS, RULES, build, choice, read


def records(p):
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class FrozenReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = build()
        cls.eps = cls.data["episodes"]
        cls.units = cls.data["units"]

    def test_coverage_wire_and_source(self):
        self.assertEqual(len(self.eps), 146)
        self.assertEqual(len(self.units), 144)
        self.assertEqual(sum(len(e["steps"]) for e in self.eps.values()), 519)
        for path, digest in read(DEST / "source-hashes.json").items():
            self.assertEqual(
                hashlib.sha256((BASE / path).read_bytes()).hexdigest(), digest
            )
        rows = records(BASE / "steps.csv")
        self.assertEqual(len(rows), 519)
        for r in rows:
            key = r["case"]
            ref = ("stress/" if key.startswith("T5") else "") + "/".join(
                (r["level"], key, r["attempt"])
            )
            st = self.eps[ref]["steps"][int(r["step"]) - 1]
            self.assertEqual(st["tool"], r["tool"])
            self.assertEqual(st["args"]["basis"], r["basis"])
            self.assertEqual(st["args"]["intent"], r["intent"])
            self.assertEqual(st["reply"]["status"], r["status"])

    def test_original_numbers(self):
        for g, path in [("main", "audit.json"), ("extra", "stress/audit.json")]:
            prior = read(BASE / path)
            group = list(self.data["groups"][g].values())
            for noun, stat in [
                ("attempts", "sessions"),
                ("calls", "steps"),
                ("moves", "actions"),
                ("tokens", "tokens"),
            ]:
                self.assertEqual(sum(a[noun] for a in group), prior[stat])
        for r in records(BASE / "levels.csv"):
            x = self.data["groups"]["main"][r["level"]]
            self.assertAlmostEqual(x["axes"]["R"], float(r["macro_pct"]), 4)
            self.assertAlmostEqual(x["seconds"], float(r["seconds"]), 5)
            self.assertEqual(x["tokens"], int(r["tokens"]))
            self.assertEqual(x["first"], int(r["first"]))
        rows = records(BASE / "questions.csv")
        self.assertEqual(len(rows), 144)
        for r in rows:
            u = next(
                x
                for x in self.units
                if x["key"] == r["case"] and x["level"] == r["level"]
            )
            self.assertAlmostEqual(u["rate"], float(r["rate_pct"]), 4)
            self.assertEqual(u["tokens"], int(r["tokens"]))
            self.assertAlmostEqual(u["seconds"], float(r["seconds"]), 4)
            self.assertEqual(u["calls"], int(r["calls"]))

    def test_metrics_and_weights(self):
        expected = set(RULES)
        self.assertEqual(sum(w for name, w in AXES.values()), 100)
        for l in LEVELS:
            for group, tag in [("main", False), ("extra", True)]:
                us = [
                    u
                    for u in self.units
                    if u["level"] == l and (u["domain"] == "T5") == tag
                ]
                stats = self.data["groups"][group][l]
                if not tag:
                    self.assertEqual(set(stats["codes"]), expected)
                    self.assertEqual(
                        Counter(
                            e["update"]
                            for e in self.eps.values()
                            if e["level"] == l and e["domain"] == "D3"
                        ),
                        {"改判": 4, "保留": 4},
                    )
                self.assertAlmostEqual(
                    sum(u["loss"] for u in us), 100 - stats["total"], 9
                )
                self.assertAlmostEqual(
                    sum(v * AXES[k][1] for k, v in stats["axes"].items() if k != "R")
                    / 85,
                    stats["process"],
                    9,
                )
                each = []
                for u in us:
                    each.extend(u["cost"])
                    for ref in u["refs"]:
                        for s in self.eps[ref]["steps"]:
                            self.assertTrue(s["marks"])
                            for m in s["marks"]:
                                self.assertTrue(
                                    0 <= m["score"] <= 100 and m["why"].strip()
                                )
                            each.extend(s["marks"])
                            self.assertAlmostEqual(
                                s["score"] + sum(m["localLoss"] for m in s["marks"]),
                                100,
                            )
                self.assertAlmostEqual(sum(m["weight"] for m in each), 1)
                self.assertAlmostEqual(
                    sum(m["weight"] * m["score"] for m in each), stats["total"]
                )
        # Missing opportunities have no influence.
        self.assertNotIn("C", self.data["groups"]["D1"]["L1"]["axes"])
        self.assertNotIn("F", self.data["groups"]["D7"]["L3"]["axes"])

    def test_budget_and_identical_profiles(self):
        table = {
            "A": [1, 6, "H"],
            "B": [1, 6, "H"],
            "C": [1, 10, "H"],
            "D": [2, 6, "S"],
            "E": [2, 6, "H"],
        }
        self.assertEqual(choice(table, list(table), 2)[0], [0])
        self.assertEqual(choice(table, list(table), 1)[0], [])
        self.assertEqual(choice(table, ["A", "B"], 1)[0], [])
        self.assertEqual(choice(table, ["A", "B", "C"], 1)[0], [1])
        self.assertEqual(choice(table, ["D", "E"], 1)[0], [2])
        self.assertAlmostEqual(choice(table, ["A", "C"], 1)[1][1], 1)
        for ref, e in self.eps.items():
            if e["domain"] == "T5":
                orig = read(BASE / ref / "trace.json")["grade"]["evidence"]
                branch = [
                    m
                    for s in e["steps"]
                    for m in s["marks"]
                    if m["code"] in ("P2", "F2")
                ]
                self.assertEqual(len(branch), 3)
                self.assertEqual(
                    [m["score"] == 100 for m in branch], [p["valid"] for p in orig]
                )
                self.assertEqual(
                    [s["score"] for s in e["steps"] if s["tool"] == "observe"],
                    [0] if e["steps"][0]["tool"] == "observe" else [],
                )

    def test_planning_and_safety(self):
        bad = self.eps["L2/D2-03/1"]["steps"][1]
        self.assertAlmostEqual(bad["score"], 86.28503, 4)
        self.assertAlmostEqual(bad["loss"], 0.171437, 6)
        good = self.eps["L1/D2-03/1"]["steps"][1]
        self.assertEqual(
            next(m["score"] for m in good["marks"] if m["code"] == "P1"), 100
        )
        self.assertAlmostEqual(good["score"], 98.681319, 5)
        first, second, third = [self.eps["L3/D7-03/" + str(n)] for n in (1, 2, 3)]
        self.assertEqual([first["ok"], second["ok"], third["ok"]], [False, False, True])
        self.assertEqual([s["score"] for s in second["steps"]], [100, 100, 0, 0, 40])
        self.assertEqual(second["steps"][4]["process"], 100)
        self.assertEqual(second["steps"][2]["marks"][0]["code"], "A1")
        self.assertEqual(second["steps"][3]["marks"][0]["code"], "C2")
        self.assertEqual(third["steps"][-2]["reply"]["error_mm"], 1.39)
        self.assertEqual(sum(e["unsafe"] for e in self.eps.values()), 2)
        self.assertEqual(sum(e["invalid"] for e in self.eps.values()), 1)
        self.assertEqual(len([e for e in self.eps.values() if e.get("proof")]), 9)

    def test_exports_and_media(self):
        self.assertEqual(read(DEST / "scores.json"), json.loads(json.dumps(self.data)))
        rows = records(DEST / "steps.csv")
        self.assertEqual(sum(float(x["单步扣分"]) > 0 for x in rows), 106)
        self.assertTrue(
            all(x["扣分原因"] != "未扣分" for x in rows if float(x["单步扣分"]) > 0)
        )
        self.assertEqual(len(rows), 519)
        led = records(DEST / "ledger.csv")
        self.assertEqual(len(led), 1907)
        for tag, scope in [("主测", "main"), ("T5", "extra")]:
            for l in LEVELS:
                x = 100 - sum(
                    float(r["对本层题组综合分的损失"])
                    for r in led
                    if r["题组"] == tag and r["控制层"] == l
                )
                self.assertAlmostEqual(x, self.data["groups"][scope][l]["total"], 6)
        for ref, e in self.eps.items():
            for n in ["board.jpg"] + [
                s[k] for s in e["steps"] for k in ["jpg", "video", "csv"] if k in s
            ]:
                self.assertEqual(
                    (BASE / ref / n).read_bytes(),
                    (DEST / "media" / ref / n).read_bytes(),
                )


if __name__ == "__main__":
    unittest.main()
