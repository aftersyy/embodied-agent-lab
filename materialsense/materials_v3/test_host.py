"""Real RUA Session, MuJoCo and stdout transport. Scripted clients only."""

import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from materials_v3.bank import ROOT
from materials_v3.carry import reference
from materials_v3.probe import scripted


class TestHost(unittest.TestCase):
    @contextmanager
    def host(self, *flags, code=0):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "verdict.json"
            args = [
                sys.executable,
                "-B",
                "-m",
                "materials_v3.host",
                "--judge",
                str(path),
                *flags,
            ]
            with subprocess.Popen(
                args,
                cwd=ROOT,
                text=True,
                encoding="utf-8",
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as p:
                try:

                    def read():
                        line = p.stdout.readline()
                        self.assertTrue(line)
                        for key in (
                            "truth",
                            "expected",
                            "grade",
                            "raw_receipt_hash",
                            "servo_path",
                            "plant",
                            "error_mm",
                            "fault",
                            "uid",
                            "case",
                            "after_bits",
                            "success",
                        ):
                            self.assertNotIn('"' + key + '":', line)
                        self.assertNotIn(str(path), line)
                        return json.loads(line)

                    def step(tool, args, **notes):
                        self.assertFalse(path.exists())
                        print(
                            json.dumps(dict(tool=tool, args=args, **notes)),
                            file=p.stdin,
                            flush=True,
                        )
                        return read()

                    result = {}
                    yield read(), step, result
                    out, err = p.communicate(timeout=20)
                    self.assertEqual((p.returncode, out, err), (code, "", ""))
                    if code == 0:
                        result.update(json.loads(path.read_text()))
                        self.assertEqual(path.stat().st_mode & 0o077, 0)
                    else:
                        self.assertFalse(path.exists())
                finally:
                    if p.poll() is None:
                        p.kill()

    def test_probe(self):
        for level in ("L1", "L2", "L3"):
            with self.subTest(level=level):
                with self.host("--key", "D1-01", "--level", level) as (
                    opening,
                    step,
                    result,
                ):
                    self.assertEqual(
                        set(opening), {"image", "instruction", "card", "tools"}
                    )
                    scripted(opening, level, step)
                self.assertTrue(result["grade"]["certified"])
                self.assertEqual(result["grade"]["touches"], 2)
                self.assertEqual(len(result["events"]), 4)
                self.assertEqual(result["decisions"][1]["opportunity_score"], 100)
                self.assertIn("intent", result["transcript"][1]["request"]["args"])

    def test_carry(self):
        with self.host("--key", "D7-01", "--level", "L3", "--fault", "both") as (
            opening,
            step,
            result,
        ):
            reference(opening, lambda a: step("drive" if "path" in a else "submit", a))
        self.assertTrue(result["grade"]["success"])

    def test_invalid_mask_and_audit(self):
        with self.host("--key", "D1-01", "--arm", "V") as (_opening, step, result):
            self.assertEqual(step("judge", {})["status"], "invalid")
            pred = {"answer": "WH", "confidence": 0.25}
            self.assertEqual(
                step("prior", pred, basis="四种等可能")["status"], "recorded"
            )
            obs = step(
                "probe",
                {
                    "guess": "WH",
                    "confidence": 0.25,
                    "site": "A",
                    "skill": "weigh",
                    "intent": "核对重量",
                },
            )
            self.assertEqual(set(obs), {"status", "mode", "site", "remaining"})
            self.assertEqual(obs["status"], "masked")
            self.assertEqual(step("submit", pred)["status"], "sealed")
        self.assertFalse(result["grade"]["legal"])
        self.assertEqual(result["transcript"][1]["request"]["basis"], "四种等可能")

    def test_interrupted(self):
        with self.host("--key", "D1-01", code=2):
            pass

    def test_cap(self):
        with self.host("--key", "D1-01") as (_, step, result):
            step("prior", {"answer": "WH", "confidence": 0.25})
            for _ in range(13):
                step("observe", {})
        self.assertFalse(result["sealed"])
        self.assertFalse(result["grade"]["strict"])
