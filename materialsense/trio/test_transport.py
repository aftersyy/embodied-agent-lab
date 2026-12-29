"""Offline API-contract tests. No credential, remote endpoint or measured output."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from kimi_trial.client import request_body
from kimi_trial.isolation import Failure, Gate, initial, tools_for
from kimi_trial.run import execute, simulator, trial

from .plan import MODELS, PINS, TASKS, run


class Transport(unittest.TestCase):
    def test_attempt_boundary(self):
        item = {
            "type": "reasoning",
            "id": "rs_test",
            "summary": [],
            "status": "completed",
            "encrypted_content": "opaque-fixture",
        }
        gate = Gate()
        gate.received(item)
        p = run.DEFAULT / "L1/D1-01/1"
        cfg = run.read(p / "trace.json")["config"]
        t = SimpleNamespace(
            engine=MODELS["kimi"],
            gate=gate,
            protocol_path=PINS,
            steps=[],
            case={"source_id": "D1-01"},
            level="L1",
            path=p,
            prompt=cfg["prompt"],
            config=cfg,
        )
        normalized = {k: v for k, v in item.items() if k != "status"}
        normalized["content"] = None
        b = {
            "model": t.engine[0],
            "stream": True,
            "input": initial(t) + [normalized],
            "tools": tools_for(t),
        }
        _, n = request_body(b, t)
        self.assertEqual(n, 1)
        copy = deepcopy(b)
        copy["input"][-1]["encrypted_content"] = "other"
        with self.assertRaises(Failure):
            request_body(copy, t)
        t.gate = Gate()
        with self.assertRaises(Failure):
            request_body(b, t)

    def test_all_initial_inputs(self):
        for level, case in TASKS:
            p = run.DEFAULT / level / case / "1"
            cfg = run.read(p / "trace.json")["config"]
            for fam in ["kimi", "deepseek"]:
                t = SimpleNamespace(
                    engine=MODELS[fam],
                    gate=Gate(),
                    protocol_path=PINS,
                    steps=[],
                    case={"source_id": case},
                    level=level,
                    path=p,
                    prompt=cfg["prompt"],
                    config=cfg,
                )
                b = {
                    "model": t.engine[0],
                    "stream": True,
                    "input": initial(t),
                    "tools": tools_for(t),
                }
                out, n = request_body(b, t)
                self.assertEqual(n, 1)
                self.assertEqual(out["reasoning"], {"effort": t.engine[1]})
                self.assertEqual(out["model"], t.engine[0])
                self.assertEqual(
                    [it["role"] for it in out["input"]],
                    ["developer", "developer", "user"],
                )
                self.assertFalse(out["store"])
                self.assertNotIn("previous_response_id", out)
                with self.assertRaises(Failure):
                    request_body(dict(b, model="foreign"), t)

    def test_dry_codex_schema(self):
        # A local endpoint ends immediately, without performing actions or saving scores.
        with tempfile.TemporaryDirectory() as tmp:
            for family in ["deepseek", "kimi"]:
                for case in [
                    "D1-01",
                    "D2-01",
                    "D3-01",
                    "D4-01",
                    "D5-01",
                    "D6-01",
                    "D7-01",
                ]:
                    for level in ("L1", "L2", "L3"):
                        with simulator() as rig:
                            t = trial(Path(tmp) / family, level, case, 1, rig)
                            t.protocol_path = PINS
                            t.engine = MODELS[family]

                            def respond(body, trial=t):
                                self.assertEqual(body["model"], trial.engine[0])
                                self.assertEqual(
                                    body["reasoning"]["effort"], trial.engine[1]
                                )

                                def event(name, **kw):
                                    yield "event: " + name
                                    yield "data: " + json.dumps({"type": name, **kw})
                                    yield ""

                                info = {
                                    "model": body["model"],
                                    "id": "resp_local",
                                    "output": [],
                                    "status": "in_progress",
                                }
                                yield from event("response.created", response=info)
                                item = {
                                    "type": "message",
                                    "id": "msg_1",
                                    "role": "assistant",
                                    "status": "completed",
                                    "content": [
                                        {
                                            "type": "output_text",
                                            "text": "local protocol test",
                                        }
                                    ],
                                }
                                yield from event(
                                    "response.output_item.added",
                                    item=item,
                                    output_index=0,
                                )
                                yield from event(
                                    "response.output_item.done",
                                    item=item,
                                    output_index=0,
                                )
                                info.update(
                                    output=[item],
                                    status="completed",
                                    usage={
                                        "total_tokens": 4,
                                        "input_tokens": 3,
                                        "output_tokens": 1,
                                    },
                                )
                                yield from event("response.completed", response=info)

                            execute(t, respond)
                            self.assertEqual(t.runtime["calls"], 0)
                            self.assertFalse(t.result["correct"])
                            self.assertEqual(len(t.metrics), 1)


if __name__ == "__main__":
    unittest.main()
