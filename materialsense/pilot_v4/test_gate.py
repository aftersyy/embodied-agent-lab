"""No network. Check single-thread membership for grouped tool delivery."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from kimi_trial.isolation import Failure, tools_for
from materials_v2.run import d

from . import protocol
from .gate import ReplayGate, initial
from .worker import Episode


class GateTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        job = next(
            x for x in protocol.jobs() if x["mode"] == "B" and x["task"] == "match"
        )
        self.t = t = Episode(Path(temp.name), job, "deepseek")
        t.config["tools"] = protocol.tools(t.env.public)
        self.g = g = ReplayGate()
        calls = []
        outputs = []
        for n, slot in enumerate("UV"):
            args = {"slot": slot, "axis": "Y", "intent": "核对签样"}
            cid = f"call_{n}"
            call = {
                "type": "function_call",
                "call_id": cid,
                "arguments": d.compact(args),
                "name": "probe",
            }
            calls.append(call)
            g.received(call)
            reply = t.env.step("probe", args)
            outputs.append(
                {
                    "type": "function_call_output",
                    "call_id": cid,
                    "output": d.compact(reply),
                }
            )
            t.steps.append({"id": cid, "args": args, "tool": "probe", "reply": reply})
        g.complete({"output": deepcopy(calls)})
        schema = tools_for(t)
        for tool in schema:
            for prop in tool["parameters"]["properties"].values():
                if "enum" in prop:
                    prop["type"] = "string"
        self.body = {"tools": schema, "input": initial(t) + calls + outputs}

    def test_group(self):
        body, n = self.g.restore(self.body, self.t)
        self.assertEqual(body, self.body["input"])
        self.assertEqual(n, 0)

    def test_alien(self):
        for i in (3, 5):
            bad = deepcopy(self.body)
            bad["input"][i]["call_id"] = "other"
            with self.assertRaises(Failure):
                self.g.restore(bad, self.t)

    def test_wrong_response(self):
        bad = deepcopy(self.body)
        bad["input"][-1]["output"] = bad["input"][-2]["output"]
        with self.assertRaises(Failure):
            self.g.restore(bad, self.t)

    def test_extra_context(self):
        bad = deepcopy(self.body)
        bad["input"].append(deepcopy(bad["input"][2]))
        with self.assertRaises(Failure):
            self.g.restore(bad, self.t)
        bad = deepcopy(self.body)
        bad["previous_response_id"] = "other_conversation"
        with self.assertRaises(Failure):
            self.g.restore(bad, self.t)
