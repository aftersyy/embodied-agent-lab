"""Read-only original D5 archive regression and in-memory edge cases."""

import csv
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from . import _valid, bank, prompt
from .analysis import FAMILIES, analyze, cohort, collect

ROOT = Path(__file__).resolve().parents[1] / "output" / "benchmark"
FIRST = {"astra": "GPT-6.3", "deepseek": "DeepSeek", "kimi": "Kimi"}


def choose(budget, dim):
    return next(
        c
        for c in bank().values()
        if c["budget"] == budget and _valid(list(c["book"].values()), budget) == {dim}
    )


def measured(c, dim):
    value = c["book"][c["expected"]][dim]
    reading = (
        {"mass_g": value},
        {"interval_mm": value},
        {"hold_N": 2.4, "depth_mm": 2 if value == "S" else 1.44},
    )[dim]
    return {
        "tool": "probe",
        "args": {
            "skill": ("weigh", "scanX", "deep")[dim],
            "site": "A",
            "basis": "公开条件",
            "intent": "确认物性",
        },
        "reply": {
            "status": "measured",
            "mode": ("weigh", "scan", "press")[dim],
            "site": "A",
            **reading,
        },
    }


def submit(c):
    return {
        "tool": "submit",
        "args": {"answer": c["expected"]},
        "reply": {"status": "sealed"},
    }


def trace(c, steps):
    return {
        "status": "done",
        "runtime": {
            "level": "L1",
            "case": c["source_id"],
            "tokens": {"totalTokens": 30, "inputTokens": 20, "outputTokens": 10},
        },
        "config": {
            "base": "base",
            "developer": "developer",
            "prompt": prompt(c, "L1"),
            "tools": [],
        },
        "steps": steps,
        "duration": 1.7,
    }


def adapt(c, steps):
    return analyze(c, trace(c, steps), "astra", "new", Path("trace.json"))


class TestAnalysis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Deliberately absent sibling path isolates tests from any live run.
        cls.rows = collect(ROOT / "__old_archive_only__")

    def old(self, family, level, key):
        return next(
            r
            for r in self.rows
            if (r["family"], r["level"], r["case"]) == (family, level, key)
        )

    def test_archive(self):
        with (ROOT / "trio-full/attempts.csv").open(encoding="utf-8-sig") as fp:
            src = {
                (r["模型"].split()[0], r["控制层"], r["题目"]): r
                for r in csv.DictReader(fp)
                if r["题目"].startswith("D5-") and r["尝试"] == "1"
            }
        self.assertEqual(len(src), 108)
        self.assertEqual(len(self.rows), 108)
        for row in self.rows:
            ref = src.pop((FIRST[row["family"]], row["level"], row["case"]))
            self.assertEqual(str(row["passed"]), ref["通过"])
            self.assertEqual(row["answer"], ref["提交"])
            for k, label in (
                ("tokens", "Token"),
                ("input_tokens", "输入"),
                ("output_tokens", "输出"),
                ("cached_tokens", "缓存"),
                ("seconds", "秒"),
            ):
                self.assertEqual(row[k], float(ref[label]))
            self.assertTrue(Path(row["board"]).is_file())
            for s in row["steps"]:
                self.assertIn("basis", s["args"])
                self.assertIn("intent", s["args"])
                self.assertTrue(s["why"])
                if s["image"]:
                    self.assertTrue(Path(s["video"]).is_file())
                if s["reply"]["status"] in ("history", "state"):
                    self.assertIsNone(s["score"])
        self.assertEqual(src, {})

    def test_denominators(self):
        for family, passed, entered in zip(
            FAMILIES, (36, 34, 33), (36, 34, 34), strict=True
        ):
            counts = cohort(self.rows, family, "old")
            self.assertEqual(counts["passed"]["yes"], passed)
            self.assertEqual(
                counts["second_method_ok"],
                {"yes": entered, "base": entered, "rate": 1.0},
            )
            self.assertEqual(counts["first_and_second_ok"]["rate"], entered / 36)
            self.assertEqual(counts["first_method_ok"]["yes"], 36)

    def test_split_failure(self):
        axis = self.old("deepseek", "L1", "D5-09")
        self.assertTrue(axis["first_and_second_ok"])
        self.assertFalse(axis["passed"])
        self.assertEqual(axis["steps"][1]["score"], 50)
        self.assertIn("Y 轴", axis["steps"][1]["why"])
        weak = self.old("deepseek", "L3", "D5-12")
        self.assertTrue(weak["passed"])
        self.assertFalse(weak["first_and_second_ok"])
        self.assertIn("1.426", str(weak["steps"]))
        self.assertEqual(weak["second_expected"], "")
        illegal = self.old("kimi", "L2", "D5-09")
        self.assertTrue(illegal["evidence_unique"])
        self.assertFalse(illegal["passed"])
        self.assertEqual(illegal["steps"][0]["score"], 0)
        self.assertIn("3.2", illegal["steps"][0]["why"])

    def test_one_shot(self):
        for dim, goal in enumerate(("质量", "间距", "软硬")):
            c = choose(1, dim)
            correct = adapt(c, [measured(c, dim), submit(c)])
            self.assertEqual(correct["goal"], goal)
            self.assertTrue(correct["passed"])
            self.assertIsNone(correct["first_and_second_ok"])
            self.assertIsNone(correct["second_method_ok"])
            wrong = adapt(c, [measured(c, (dim + 1) % 3), submit(c)])
            self.assertEqual(wrong["steps"][0]["score"], 50)
            self.assertFalse(wrong["first_method_ok"])
            self.assertTrue(wrong["first_reading_valid"])
            self.assertFalse(wrong["passed"])

    def test_missed_branch(self):
        c = choose(2, 0)
        row = adapt(c, [measured(c, 0), submit(c)])
        self.assertIs(row["second_method_ok"], False)
        self.assertFalse(row["first_and_second_ok"])
        self.assertEqual(row["second_action"], "无")
        self.assertIn(row["second_expected"], ("按压", "扫纹"))
        self.assertIn("未进行次测", row["reason"])
        blank = adapt(c, [submit(c)])
        self.assertFalse(blank["first_reading_valid"])
        self.assertFalse(blank["first_method_ok"])
        self.assertFalse(blank["passed"])

    def test_over_budget(self):
        c = choose(1, 0)
        again = measured(c, 0)
        again["reply"] = {"status": "over_budget"}
        row = adapt(c, [measured(c, 0), again, submit(c)])
        self.assertFalse(row["passed"])
        self.assertEqual(row["steps"][1]["score"], 0)
        self.assertIn("预算", row["steps"][1]["why"])

    def test_partial_run(self):
        root = ROOT / "__in_memory__" / "test"
        c = choose(1, 0)
        target = root / "astra" / "raw" / "L1" / c["source_id"] / "1" / "trace.json"
        complete = trace(c, [measured(c, 0), submit(c)])
        running = {**complete, "status": "running"}
        files = {target: running, target.parents[1] / "2" / "trace.json": complete}
        with (
            patch.object(Path, "is_file", lambda p: p in files),
            patch.object(Path, "read_text", lambda p: json.dumps(files[p])),
        ):
            self.assertEqual(collect(root), [])
            files[target] = complete
            rows = collect(root)
        self.assertEqual(len(rows), 1)
        n = cohort(rows, "astra", "new", "L1")
        self.assertEqual(n["coverage"], 1 / 18)
        self.assertIsNone(n["passed"]["rate"])
        self.assertEqual(n["passed"]["base"], 18)
        self.assertEqual(n["first_and_second_ok"]["base"], 12)
        self.assertEqual(cohort(rows, "astra", "new", "L1", 1)["planned"], 6)
        with self.assertRaises(ValueError):
            cohort(rows + rows, "astra", "new")
