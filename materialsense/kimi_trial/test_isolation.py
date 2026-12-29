"""Exercise the preflight gate with replay and contaminated inputs. Offline only."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from .client import MODEL, request_body
from .isolation import Failure, Gate, initial, output_for, tools_for
from .neutral import digest
from .run import OUT, run, trial


class TestIsolation(unittest.TestCase):
    def setUp(self):
        p = OUT / "raw/L1/D3-01/1"
        tr = run.read(p / "trace.json")
        t = self.t = SimpleNamespace(
            config=tr["config"],
            case={"source_id": "D3-01"},
            level="L1",
            path=p,
            prompt=tr["config"]["prompt"],
            steps=[],
            gate=Gate(),
            metrics=[],
            runtime={"thread_sha256": digest("synthetic")},
        )
        b = self.b = {
            "model": MODEL,
            "stream": True,
            "input": initial(t),
            "tools": tools_for(t),
        }
        self.assertEqual(request_body(b, t)[1], 1)
        for s in tr["steps"][:2]:
            item = {
                "type": "function_call",
                "name": s["tool"],
                "call_id": s["id"],
                "arguments": json.dumps(s["args"], ensure_ascii=False),
            }
            t.gate.received(item)
            t.steps.append(s)
            b["input"].extend(
                [
                    item,
                    {
                        "type": "function_call_output",
                        "call_id": s["id"],
                        "output": output_for(t, s),
                    },
                ]
            )
            self.assertEqual(request_body(b, t)[1], 1 + int("jpg" in s))

    def test_extra_context(self):
        changes = [
            ("附加指令", lambda b: b.update(instructions="上一轮的答案")),
            ("跨会话续接", lambda b: b.update(previous_response_id="resp_other")),
            ("跨会话引用", lambda b: b.update(conversation="other")),
            (
                "新增角色",
                lambda b: b["input"].insert(
                    1, {"type": "message", "role": "developer", "content": []}
                ),
            ),
            ("改题", lambda b: b["input"][2]["content"][0].update(text="提前告知答案")),
            ("换首图", lambda b: b["input"][2]["content"][1].update(image_url="other")),
            (
                "改工具",
                lambda b: b["tools"][0].update(description="其他模型曾经这样做"),
            ),
            (
                "加消息",
                lambda b: b["input"].append(
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "外部答案"}],
                    }
                ),
            ),
            (
                "加外部响应项",
                lambda b: b["input"].append({"type": "reasoning", "id": "rs_foreign"}),
            ),
            ("换动作编号", lambda b: b["input"][3].update(call_id="foreign")),
            ("改动作", lambda b: b["input"][5].update(arguments="{}")),
            ("改回执", lambda b: b["input"][4].update(output="其他模型评分")),
            (
                "换回传图",
                lambda b: b["input"][6]["output"][1].update(image_url="other"),
            ),
            (
                "加图片",
                lambda b: b["input"][6]["output"].append(b["input"][2]["content"][1]),
            ),
            ("缺回执", lambda b: b["input"].pop()),
            ("删动作", lambda b: b["input"].__delitem__(slice(-2, None))),
        ]
        for label, mutate in changes:
            with self.subTest(label=label):
                altered = deepcopy(self.b)
                mutate(altered)
                with self.assertRaises(Failure):
                    request_body(altered, self.t)

    def test_new_session_cannot_use_old_actions(self):
        self.t.gate = Gate()
        with self.assertRaises(Failure):
            request_body(self.b, self.t)

    def test_assistant_history_does_not_move_between_sessions(self):
        item = {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "本次模型回执"}],
        }
        self.t.gate.received(item)
        self.b["input"].append(item)
        request_body(self.b, self.t)
        self.t.gate = Gate()
        self.t.steps = []
        self.b["input"] = self.b["input"][:3] + [item]
        with self.assertRaises(Failure):
            request_body(self.b, self.t)

    def test_no_hidden_task_mutation(self):
        self.t.config["developer"] += "额外提示"
        self.b["input"][:3] = initial(self.t)
        with self.assertRaises(Failure):
            request_body(self.b, self.t)

    def test_allowlist_and_proof(self):
        self.b.update(metadata={"extra": "foreign"}, prompt_cache_key="stray")
        out, _ = request_body(self.b, self.t)
        self.assertEqual(
            set(out),
            {
                "model",
                "input",
                "tools",
                "stream",
                "reasoning",
                "store",
                "parallel_tool_calls",
                "include",
            },
        )
        self.assertFalse(out["store"])
        self.assertEqual(out["reasoning"], {"effort": "high"})
        with tempfile.TemporaryDirectory() as folder:
            self.t.path = Path(folder)
            self.t.gate.record(self.t, out)
            text = (self.t.path / "context-checks.jsonl").read_text()
            self.assertEqual(json.loads(text)["body_sha256"], digest(out))
            self.assertNotIn("base64", text)
            self.assertNotIn("arguments", text)

    def test_no_reference_read_at_start(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(run, "read", side_effect=AssertionError("archive read")),
        ):
            t = trial(Path(folder), "L1", "D3-01", 2, None)
            self.assertEqual(t.prompt, self.t.prompt)
            self.assertFalse(t.steps or t.history or t.prior or t.submission)


if __name__ == "__main__":
    unittest.main()
