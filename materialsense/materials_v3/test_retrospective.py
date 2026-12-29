"""Offline tests for the archived V2 readout. No SDK or credentials required."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from . import retrospective as r


class ParsingTests(unittest.TestCase):
    def test_detection_is_target_blind(self):
        self.assertEqual(r.parse("D1", " ls "), ("LS", "code"))
        self.assertEqual(r.parse("D6", "N+T+V"), ("N+T+V", "code"))
        for d, x in [
            ("D3", "W or L"),
            ("D4", "答案 A"),
            ("D7", "175 or 215"),
            ("D6", "N+N"),
            ("D6", "V+N"),
            ("D2", "YN?"),
        ]:
            self.assertEqual(r.parse(d, x), (None, "unresolved"))

    def test_consistency_required(self):
        text = "W（实测230g，达到170g阈值）"
        cut = "阈值 170g"
        self.assertEqual(r.parse("D3", text, cut, 230)[0], "W")
        for s, p, m in [
            (text, cut, 200),
            (text, "阈值 200g", 230),
            (text + "另一个选择L", cut, 230),
            (text.replace("230", "100"), cut, 100),
        ]:
            self.assertIsNone(r.parse("D3", s, p, m)[0])
        self.assertEqual(r.parse("D7", "delivered 175", "", 175, True)[0], "175")
        for m, b in [(175, False), (185, True), (None, True)]:
            self.assertIsNone(r.parse("D7", "delivered 175", "", m, b)[0])


@unittest.skipUnless(r.SOURCE.is_file(), "没有封存 V2 主测")
class FrozenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = r.SOURCE.read_bytes()
        cls.data = json.loads(cls.source)
        cls.summary, cls.tables = r.calculate(cls.data)

    def test_frozen_step_parity(self):
        path = r.SOURCE.with_name("steps.csv")
        if not path.exists():
            self.skipTest("原步骤对照表不可用")
        with path.open(encoding="utf-8-sig") as fh:
            old = {z["步骤链接"]: z for z in csv.DictReader(fh)}
        self.assertEqual(len(old), 1527)
        for s in self.tables["steps"]:
            before = old.pop(s["link"].split("trio-full/")[1])
            self.assertAlmostEqual(float(before["单步分"]), s["v2_score"], places=7)
            self.assertAlmostEqual(float(before["扣分"]), s["v2_loss"], places=7)
            self.assertEqual(before["扣分说明"], s["v2_reasons"])
        self.assertFalse(old)

    def test_protocol_and_physical_delivery_remain_separate(self):
        audit = self.summary["format_audit"]
        self.assertEqual(
            {x["ref"] for x in audit}, {"deepseek/L2/D3-06/1", "deepseek/L2/D7-02/2"}
        )
        self.assertTrue(all(x["semantic"] and not x["strict"] for x in audit))
        self.assertTrue(
            all(m["d3_fixed"] == m["d3_wrong"] for m in self.summary["models"].values())
        )
        self.assertTrue(
            all(
                m["d7_delivered"] == 11 and m["d7_n"] == 12
                for m in self.summary["models"].values()
            )
        )
        m = self.summary["all_attempts"]
        self.assertEqual(sum(v["semantic_blocked"] for v in m.values()), 22)
        self.assertEqual(sum(v["exact_blocked"] for v in m.values()), 20)
        self.assertEqual(sum(v["n"] - v["strict"] for v in m.values()), 31)

    def test_aggregation_and_pairing(self):
        q = self.summary
        for key, m in q["models"].items():
            self.assertEqual(m["n"], 120)
            self.assertEqual(m["base_cases"], 40)
            self.assertEqual(
                q["all_attempts"][key]["tokens"], self.data["averages"][key]["tokens"]
            )
            self.assertEqual(
                q["all_attempts"][key]["steps"], self.data["averages"][key]["calls"]
            )
            self.assertEqual(
                sum(v[key]["strict"] for v in q["levels"].values()), m["strict"]
            )
            self.assertEqual(
                sum(v[key]["strict"] for v in q["domains"].values()), m["strict"]
            )
            self.assertTrue(0 <= m["brier"] <= 1)
        for p in self.tables["paired"]:
            self.assertEqual(
                p["a_only"] + p["b_only"] + p["both"] + p["neither"], p["n"]
            )
            self.assertAlmostEqual(
                100 * (p["a_only"] - p["b_only"]) / p["n"], p["difference_pp"]
            )
            self.assertLessEqual(p["loo_min_pp"], p["difference_pp"] + 1e-7)
            self.assertGreaterEqual(p["loo_max_pp"], p["difference_pp"] - 1e-7)
        pair = next(p for p in q["pairs"] if p["a"] == "kimi" and p["b"] == "deepseek")
        self.assertEqual(
            (pair["a_only"], pair["b_only"], pair["both"], pair["neither"]),
            (8, 6, 102, 4),
        )
        self.assertAlmostEqual(pair["loo_min_pp"], 0)

    def test_post_stop_and_history(self):
        q = self.summary["all_attempts"]["deepseek"]
        self.assertEqual(
            (q["history"], q["empty"], q["stops"], q["post_stop"]), (90, 79, 1, 6)
        )
        self.assertTrue(
            all(not z["evidence_ops"] for z in self.tables["steps"] if z["history"])
        )
        self.assertTrue(
            all(not z["stops"] for z in self.tables["steps"] if z["post_stop"])
        )

    def test_exports_and_immutable_source(self):
        with tempfile.TemporaryDirectory() as f:
            folder = Path(f)
            r.export(dest=folder)
            result = json.loads((folder / "summary.json").read_text())
            self.assertEqual(result["models"], self.summary["models"])
            for name, n in [
                ("attempts", 389),
                ("steps", 1527),
                ("paired", 96),
                ("groups", 192),
            ]:
                with (folder / (name + ".csv")).open(encoding="utf-8-sig") as stream:
                    self.assertEqual(len(list(csv.DictReader(stream))), n)
            self.assertTrue((folder / "README.md").is_file())
        self.assertEqual(self.source, r.SOURCE.read_bytes())


if __name__ == "__main__":
    unittest.main()
