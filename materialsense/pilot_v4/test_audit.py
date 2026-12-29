"""All mock runs stay in memory. No worker, external model, service, or real run is used."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from materials_v4.host import Trial, request

from . import audit


def example(row, family="astra", invalid=False, timeout=False):
    cfg = {"task": row["task"], "key": row["key"], "mode": row["mode"], "fault": None}
    trial = Trial(SimpleNamespace(**cfg))
    opening = trial.public
    inputs = {"prompt": audit.prompt(opening), "image": "image" in opening}
    steps = []
    transcript = []
    if timeout:
        outputs = [{"tool": "unknown", "args": {}}] * (
            8 if row["task"] == "match" else 7
        )
    else:
        outputs = [{"tool": "unknown", "args": {}}] if invalid else []
        if row["task"] == "match":
            probe = {"slot": "U", "axis": "X", "intent": "核验阻力"}
            submit = {"slot": "V", "confidence": 0.4}
        else:
            probe = {
                "site": opening["order"]["site"],
                "action": "low",
                "intent": "检查工位",
            }
            submit = {"decision": "reject", "pred_mm": 0, "set_N": 0, "confidence": 0.4}
        if "probe" in opening["tools"]:
            outputs.append({"tool": "probe", "args": probe})
        outputs.append({"tool": "submit", "args": submit})
    for output in outputs:
        req = request(json.dumps(output), trial.tools)
        reply = trial.step(req["tool"], req["args"]) if req else trial.step("", {})
        transcript.append({"request": req, "reply": reply})
        steps.append(
            {
                "input": deepcopy(inputs),
                "output": output,
                "cost": None,
                "call_id": str(len(steps)),
            }
        )
        inputs = reply
    trial.finalize()
    thread = audit.digest((family + row["slot"]).encode())
    model, effort, provider = audit.MODELS[family]
    info = audit.instructions(opening)
    stamp = {
        **audit.stamp_fields(info),
        "accepted": True,
        "request": 1,
        "model": model,
        "effort": effort,
        "thread_sha256": thread,
        "body_sha256": "a" * 64,
        "input_sha256": "b" * 64,
        "own_steps": 0,
    }
    return {
        "config": cfg,
        "family": family,
        "slot": row["slot"],
        "opening": opening,
        "protocol": row["protocol"],
        "instructions": info,
        "thread": thread,
        "runtime": {
            "model": model,
            "effort": effort,
            "provider": provider,
            "ephemeral": True,
            "thread_sha256": thread,
            "networkAccess": False,
            "isolatedDynamicTools": True,
            "instructionSources": [],
        },
        "usage": [
            {
                "model": model,
                "effort": effort,
                "input": 21,
                "output": 10,
                "cached": 0,
                "total": 31,
                "images": int("image" in opening),
            }
        ],
        "checks": [] if family == "astra" else [stamp],
        "sealed": trial.sealed,
        "steps": steps,
        "grade": {k: v for k, v in trial.grade.items() if k != "events"},
        "events": trial.env.events,
        "transcript": transcript,
        "cost": {
            "tokens": 31,
            "input_tokens": 21,
            "output_tokens": 10,
            "cached_tokens": 0,
            "seconds": 1.7,
        },
    }


def as_entry(r):
    return r["family"], r["slot"], json.dumps(r).encode()


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = audit.load_plan()
        cls.modes = {(r["task"], r["mode"]): r for r in cls.plan.values()}
        cls.row = cls.modes["match", "B"]

    def test_all_frozen_openings_and_replay_modes(self):
        self.assertEqual((len(self.plan), len(self.modes)), (156, 7))
        report = audit.audit(
            self.plan, (as_entry(example(r)) for r in self.modes.values())
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["verified"], 7)
        self.assertEqual(report["missing"], 461)
        self.assertEqual(report["status"], "in_progress")
        self.assertFalse(report["complete"])

    def test_all_three_models_and_matching_slot(self):
        entries = [as_entry(example(self.row, f)) for f in audit.FAMILIES]
        report = audit.audit({self.row["slot"]: self.row}, entries)
        self.assertEqual(report["paired_verified"], 1)
        self.assertTrue(report["complete"])
        self.assertEqual(report["unique_threads"], 3)

    def test_invalid_action_or_timeout_is_not_an_audit_error(self):
        for task in ("match", "assembly"):
            row = self.modes[task, "B"]
            for option in ("invalid", "timeout"):
                with self.subTest(task=task, option=option):
                    r = example(row, **{option: True})
                    result = audit.check_run(r, "astra", row)
                    self.assertEqual(result["sealed"], int(option != "timeout"))
                    self.assertFalse(r["grade"]["quality"])

    def test_tampered_inputs_opening_or_judge_are_rejected(self):
        for path, value in [
            (("opening", "task"), "other"),
            (("previous_response_id",), "other"),
            (("instructions", "developer"), "other"),
            (("instructions", "board_digest"), "other"),
            (("instructions", "tools", 0, "name"), "other"),
            (("protocol",), "other"),
            (("config", "mode"), "A"),
            (("sealed",), False),
            (("cost", "tokens"), 30),
            (("cost", "seconds"), -1),
            (("steps", 0, "input", "image"), True),
            (("steps", 1, "input", "extra"), "other model"),
            (("steps", 0, "output", "args", "axis"), "Y"),
            (("transcript", 0, "reply", "ratio"), 99),
            (("events", 0, "why"), "corrupted"),
            (("grade", "quality"), True),
            (("grade", "answer"), "U"),
        ]:
            with self.subTest(path=path):
                r = example(self.row)
                obj = r
                for field in path[:-1]:
                    obj = obj[field]
                obj[path[-1]] = value
                report = audit.audit(self.plan, [as_entry(r)])
                self.assertEqual(report["invalid"], 1)
                self.assertFalse(report["ok"])

    def test_shared_threads_invalidate_both_models(self):
        x, y = example(self.row, "kimi"), example(self.row, "deepseek")
        y["thread"] = x["thread"]
        y["runtime"]["thread_sha256"] = x["thread"]
        y["checks"][0]["thread_sha256"] = x["thread"]
        report = audit.audit(self.plan, map(as_entry, (x, y)))
        self.assertEqual((report["verified"], report["invalid"]), (0, 2))
        self.assertEqual(len(report["shared_threads"]), 1)
        self.assertNotIn(x["thread"], json.dumps(report))

    def test_provider_metadata_cannot_inherit_history(self):
        for path, value in [
            (("runtime", "thread_sha256"), "a" * 64),
            (("runtime", "instructionSources"), ["other"]),
            (("usage", 0, "input"), 11),
            (("checks", 0, "own_steps"), 1),
            (("checks", 0, "accepted"), False),
            (("checks", 0, "tool_schema_sha256"), "b" * 64),
            (("checks", 0, "protocol", "prompt"), "c" * 64),
            (("steps", 1, "call_id"), "0"),
        ]:
            with self.subTest(path=path):
                r = example(self.row, "kimi")
                obj = r
                for field in path[:-1]:
                    obj = obj[field]
                obj[path[-1]] = value
                with self.assertRaises(audit.Rejected):
                    audit.check_run(r, "kimi", self.row)

    def test_duplicate_fields_nonfinite_numbers_and_missing_rows(self):
        for data in (b'{"thread":0,"thread":1}', b'{"x":NaN}', b"{", b"null"):
            with self.subTest(data=data):
                report = audit.audit(self.plan, [("kimi", self.row["slot"], data)])
                self.assertEqual((report["missing"], report["invalid"]), (467, 1))
        report = audit.audit(self.plan, [("kimi", "V4-0000", None)])
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], 468)

    def test_past_end_and_truncation(self):
        for extra in (True, False):
            r = example(self.row)
            for field in ("transcript", "steps"):
                if extra:
                    r[field].append(deepcopy(r[field][-1]))
                else:
                    r[field].pop()
            with self.assertRaises(audit.Rejected):
                audit.check_run(r, "astra", self.row)


if __name__ == "__main__":
    unittest.main()
