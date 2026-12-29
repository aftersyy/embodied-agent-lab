"""Offline checks of the three-specimen replay and the private/public boundary."""

import json
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from . import leather as lib


class LeatherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = lib.read_records()
        cls.audit = json.loads((lib.OUT / "audit.json").read_text())
        cls.summary = json.loads((lib.OUT / "summary.json").read_text())

    def test_inventory_and_anonymity(self):
        self.assertEqual(len(self.rows), 135)
        self.assertEqual({r["sample"] for r in self.rows}, set("ABC"))
        self.assertEqual(
            Counter(r["condition"] for r in self.rows), {c: 9 for c in lib.CODES}
        )
        self.assertEqual(self.summary["catalog"]["h5_in_archive"], 0)
        for seq in (self.rows, self.audit, self.summary):
            text = json.dumps(seq, ensure_ascii=False, allow_nan=False)
            for word in (
                "/Users/",
                "Leather_",
                "h5_path",
                "specimen_id",
                "created_time",
                "host_time",
            ):
                self.assertNotIn(word, text)

    def test_audit_matches_rows(self):
        self.assertEqual(len(self.rows), len(self.audit))
        for r, a in zip(self.rows, self.audit):
            for k in ("repeat", "sample", "condition"):
                self.assertEqual(r[k], a[k])
            self.assertEqual(r["valid"], a["reason"] is None)
            if not r["valid"]:
                self.assertTrue(all(r[k] is None for k in lib.OBS))
            elif r["condition"].startswith("S"):
                self.assertAlmostEqual(
                    r["drag_N"] / r["normal_N"], r["ratio"], delta=0.00006
                )
        self.assertEqual(
            lib.summarize(self.summary["catalog"], self.rows, self.audit), self.summary
        )
        self.assertEqual(self.summary["n_valid"], 103)
        self.assertEqual(self.summary["n_missing_complete_flag"], 45)

    def test_matched_comparisons_keep_units(self):
        self.assertEqual(len(self.summary["slide_pairs"]), 12)
        self.assertEqual(self.summary["strict_pairs"], 6)
        for pair in self.summary["slide_pairs"]:
            low, high = map(lib.condition, (pair["low"], pair["high"]))
            for k in ("axis", "speed_mm_s"):
                self.assertEqual(low[k], high[k])
            self.assertEqual((low["load_N"], high["load_N"]), (0.5, 4.0))
            self.assertGreaterEqual(min(pair["n_low"], pair["n_high"]), 2)
        self.assertEqual(len(self.summary["press_pairs"]), 3)

    def test_openings_identical_and_only_sensor_feedback_public(self):
        openings = []
        for s in "ABC":
            for i in range(1, 4):
                info, read = lib.replay(self.rows, s, i)
                openings.append(info)
                self.assertEqual(read("S08")["status"], "invalid")
                rr = read("S02")
                self.assertEqual(set(rr), {"condition", "ratio", "remaining", "status"})
                self.assertEqual(rr["remaining"], 1)
                self.assertEqual(read("S02")["ratio"], rr["ratio"])
                self.assertEqual(read("S04"), {"status": "exhausted", "remaining": 0})
        self.assertTrue(all(x == openings[0] for x in openings))

    def test_invalid_or_missing_repeat_cannot_be_an_identifier(self):
        with self.assertRaises(ValueError):
            lib.replay(self.rows, "A", 1, menu=("S03",))
        with self.assertRaises(ValueError):
            lib.replay(self.rows, "A", True)
        for bad in ([self.rows[0]] * 2, [{**self.rows[0], "normal_N": float("nan")}]):
            with (
                patch.object(Path, "read_text", return_value=json.dumps(bad)),
                self.assertRaises(ValueError),
            ):
                lib.read_records()


if __name__ == "__main__":
    unittest.main()
