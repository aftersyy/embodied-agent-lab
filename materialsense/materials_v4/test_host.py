"""Real RUA Session, MuJoCo and stdout transport. Scripted clients only."""

import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from materials_v3.bank import ROOT
from materials_v4.assembly import policy
from materials_v4.host import request, verify_public
from materials_v4.tempo import reference


class TestHost(unittest.TestCase):
    @contextmanager
    def host(self, *flags, code=0):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "verdict.json"
            args = [
                sys.executable,
                "-B",
                "-m",
                "materials_v4.host",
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
                            "info",
                            "scores",
                            "quality",
                            "key",
                            "reference_mm",
                            "condition",
                            "fit",
                            "actual",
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

    def test_assembly(self):
        for mode in ("A", "B", "masked", "drift"):
            with self.subTest(mode=mode):
                with self.host(
                    "--task", "assembly", "--key", "dev-03", "--mode", mode
                ) as (opening, step, result):
                    policy(opening, step, "repeat" if mode == "drift" else "guided")
                self.assertEqual(result["grade"]["quality"], int(mode != "masked"))
                self.assertTrue(result["sealed"])

    def test_tempo(self):
        with self.host("--task", "tempo", "--key", "D7-01") as (opening, step, result):
            receipt = reference(opening, step)
            self.assertEqual(
                receipt, {"status": "sealed", "done": True, "time_ms": 1200}
            )
        self.assertEqual(result["protocol"], result["grade"]["opening"])
        self.assertEqual(len(result["transcript"]), 60)
        self.assertTrue(result["grade"]["success"])
        self.assertEqual(result["events"][-1]["reply"]["status"], "delivered")

    def test_unknown_tool(self):
        with self.host("--task", "assembly", "--key", "dev-01", "--mode", "A") as (
            opening,
            step,
            result,
        ):
            self.assertEqual(step("assess", {})["status"], "invalid")
            self.assertEqual(step("probe", {})["status"], "invalid")
            policy(opening, step, "guided")
        self.assertFalse(result["grade"]["quality"])

    def test_invalid_motion(self):
        with self.host("--task", "tempo", "--key", "D7-01") as (_, step, result):
            self.assertEqual(step("advance", {"delta_mm": 5})["status"], "sealed")
        self.assertFalse(result["grade"]["success"])

    def test_interrupted(self):
        with self.host("--task", "assembly", "--key", "dev-01", code=2):
            pass

    def test_private_info(self):
        for k in ("info", "scores", "fault", "quality", "reference_mm"):
            with self.assertRaises(RuntimeError):
                verify_public({"fixed": [{k: 1}]})

    def test_bad_payload(self):
        tools = {"x": {"input_schema": {"type": "object"}}}
        for line in [
            b'{"tool":"x","tool":"x","args":{}}',
            b'{"tool":"x","args":{},"info":1}',
            b'{"tool":"x","args":{"v":NaN}}',
        ]:
            self.assertIsNone(request(line, tools))

    def test_match(self):
        from materials_v4.match import policy as match_policy

        records = {}
        for mode in ("A", "B", "blank"):
            with self.subTest(mode=mode):
                with self.host("--task", "match", "--key", "R001", "--mode", mode) as (
                    opening,
                    step,
                    result,
                ):
                    self.assertEqual(opening["reference"] is None, mode == "blank")
                    self.assertEqual("probe" in opening["tools"], mode == "B")
                    match_policy(opening, step, "all")
                self.assertEqual(result["grade"]["queries"], 6 if mode == "B" else 0)
                self.assertTrue(result["sealed"])
                records[mode] = result["grade"]
        for key in ("answer", "quality", "expected"):
            self.assertEqual(records["A"][key], records["B"][key])

    def test_match_repeated_and_cap(self):
        with self.host("--task", "match", "--key", "R001") as (_, step, result):
            for i in range(8):
                r = step(
                    "probe",
                    {"slot": "U", "axis": "Y", "intent": "确认表面阻力"},
                    basis="签样包含 Y 向记录",
                )
                self.assertEqual(r["status"], "invalid" if i else "measured")
        self.assertFalse(result["sealed"])
        self.assertFalse(result["grade"]["quality"])
        self.assertEqual(
            result["transcript"][0]["request"]["basis"], "签样包含 Y 向记录"
        )
