"""Build local host-shaped records using the original offline D9 and D10 judges."""

import json
import unittest
from copy import deepcopy

from materials_v4 import assembly, match

from .score import annotate


def record(env, policy):
    opening = env.opening()
    trace = []

    def send(tool, args):
        reply = env.step(tool, args)
        trace.append(
            {"request": {"tool": tool, "args": args} if tool else None, "reply": reply}
        )
        return reply

    policy(opening, send)
    grade = env.assess()
    return {
        "config": {
            "task": "assembly" if isinstance(env, assembly.Assembly) else "match",
            "key": env.key,
            "mode": env.mode,
        },
        "opening": opening,
        "grade": {k: v for k, v in grade.items() if k != "events"},
        "events": env.events,
        "transcript": trace,
        "sealed": trace[-1]["reply"]["status"] == "sealed",
        "family": "offline",
        "slot": "one",
        "protocol": "local",
    }


def pad(mode="B", key="dev-03", kind="guided"):
    return record(
        assembly.Assembly(key, mode), lambda o, step: assembly.policy(o, step, kind)
    )


class ScoreTests(unittest.TestCase):
    def checked(self, row):
        before = deepcopy(row)
        out = annotate(row)
        self.assertEqual(row, before)
        self.assertEqual(len(out), len(row["transcript"]))
        json.dumps(out, allow_nan=False)
        for item in out:
            self.assertEqual(set(item), {"score", "parts", "note", "why"})
            self.assertTrue(all(x in (0, 1, None) for x in item["parts"].values()))
            if item["score"] is not None:
                self.assertTrue(0 <= item["score"] <= 100)
                if item["score"] < 100:
                    self.assertTrue(item["why"])
        return out

    def test_normal(self):
        row = pad()
        result = self.checked(row)
        self.assertEqual([s["score"] for s in result], [100, 100, 100, 100])
        self.assertEqual(result[0]["parts"]["是否需要检测"], 1)
        self.assertNotIn("是否需要检测", result[1]["parts"])
        self.assertEqual(self.checked(pad("A"))[0]["score"], 100)

    def test_no_touch(self):
        result = self.checked(pad("masked", "dev-01"))
        self.assertEqual(result[0]["score"], 100)
        self.assertEqual(result[0]["parts"]["是否需要检测"], 1)
        self.assertEqual(self.checked(pad("B", "dev-01", "fixed"))[0]["score"], 0)

    def test_masked(self):
        row = pad("masked", "dev-02")
        self.assertEqual(row["grade"]["quality"], 1)
        result = self.checked(row)
        self.assertEqual([s["score"] for s in result], [None, None])
        self.assertTrue(all(not s["why"] for s in result))
        self.assertEqual(self.checked(pad("masked"))[-1]["score"], None)

    def test_drift_extra(self):
        bad = self.checked(pad("drift"))
        self.assertEqual(bad[1]["score"], 100)
        self.assertEqual(bad[-1]["score"], 0)
        good = self.checked(pad("drift", kind="repeat"))
        self.assertEqual(good[-1]["score"], 100)
        self.assertEqual([s["score"] for s in good[3:-1]], [None, None])

    def test_bad_setting_and_order(self):
        row = pad(kind="deep")
        self.assertTrue(row["events"][2]["over"])
        parts = self.checked(row)
        self.assertEqual(parts[2]["score"], 0)
        self.assertEqual(parts[-1]["score"], 0)
        self.assertAlmostEqual(self.checked(pad(kind="fixed"))[0]["score"], 75)

        def bad(o, step):
            step("probe", {"site": "B", "action": "scanX", "intent": "核对节距"})
            step(
                "submit",
                {"decision": "reject", "pred_mm": 0, "set_N": 0, "confidence": 0.5},
            )

        result = self.checked(record(assembly.Assembly("dev-03"), bad))
        self.assertEqual(result[0]["score"], 50)
        self.assertEqual(len(result[0]["why"]), 2)

    def test_masked_unsafe(self):
        row = pad("B", kind="deep")

        def unsafe(o, step):
            for e in row["events"]:
                step(e["tool"], e["args"])

        result = self.checked(record(assembly.Assembly("dev-03", "masked"), unsafe))
        self.assertEqual(result[2]["score"], 0)
        self.assertEqual(result[-1]["score"], 0)

    def test_submit_contract_and_missing_evidence(self):
        for pred in (0, 0.45):

            def reject(o, step, p=pred):
                step(
                    "submit",
                    {"decision": "reject", "pred_mm": p, "set_N": 0, "confidence": 0.5},
                )

            row = record(assembly.Assembly("dev-02"), reject)
            self.assertEqual(row["grade"]["quality"], int(not pred))
            self.assertEqual(self.checked(row)[0]["score"], 0)

    def test_signature_controls(self):
        for mode in ("A", "B", "blank"):
            row = record(
                match.Match("R001", mode), lambda o, step: match.policy(o, step, "all")
            )
            result = self.checked(row)
            if mode == "blank":
                self.assertIsNone(result[-1]["score"])
            else:
                self.assertEqual(result[-1]["score"], 100 * row["grade"]["quality"])
            if mode == "B":
                self.assertEqual(len(result), 7)
                self.assertTrue(all(i["score"] is None for i in result[:-1]))
                self.assertIn("6/6", result[-2]["note"])

    def test_repeated_and_cap(self):
        def repeat(o, step):
            for _ in range(8):
                step("probe", {"slot": "U", "axis": "Y", "intent": "同向复核"})

        result = self.checked(record(match.Match("R001", "B"), repeat))
        self.assertEqual(result[1]["score"], 0)
        self.assertIn("重复", result[1]["why"][0])
        self.assertIn("未提交", result[-1]["note"])

    def test_invalid_and_blind_guess(self):
        def invalid(o, step):
            step("", {})
            step("submit", {"slot": "V", "confidence": 0.3})

        result = self.checked(record(match.Match("R001", "B"), invalid))
        self.assertEqual(result[0]["score"], 0)
        self.assertIsNone(result[1]["score"])

    def test_alignment(self):
        row = pad()
        row["transcript"][0]["reply"] = {"status": "invalid"}
        with self.assertRaises(ValueError):
            annotate(row)
        row["transcript"].pop()
        with self.assertRaises(ValueError):
            annotate(row)
