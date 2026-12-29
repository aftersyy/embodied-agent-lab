"""One anonymous Codex thread per case. RUA V4 tools only."""

import json
import subprocess
import time
from importlib.metadata import version

from kimi_trial.client import KimiClient
from kimi_trial.isolation import Failure, check
from kimi_trial.neutral import digest, dynamic_tools
from materials_v2.run import d
from materials_v4 import host

from .protocol import BASE, GUIDE, check_pins


class Shared:
    def start(self, tools):
        self.tools = tools
        self.request(
            "initialize",
            {
                "clientInfo": {
                    "name": "material_bench",
                    "title": "MaterialSense",
                    "version": "1.0",
                },
                "capabilities": {"experimentalApi": True},
            },
        )
        self.send({"method": "initialized", "params": {}})
        t = self.trial
        model, effort, name = t.engine
        if name == "openai":
            models = self.request("model/list", {"limit": 100})["data"]
            check(
                any(
                    m["id"] == model
                    and any(
                        e["reasoningEffort"] == effort
                        for e in m["supportedReasoningEfforts"]
                    )
                    for m in models
                ),
                "指定型号或推理强度不可用",
            )
        t.config["tools"] = dynamic_tools(tools)
        check_pins(t)
        params = {
            "model": model,
            "modelProvider": name,
            "allowProviderModelFallback": False,
            "ephemeral": True,
            "isolatedDynamicTools": True,
            "cwd": self.work,
            "approvalPolicy": "never",
            "environments": [],
            "sandbox": "read-only",
            "baseInstructions": BASE,
            "developerInstructions": GUIDE,
            "dynamicTools": t.config["tools"],
        }
        r = self.request("thread/start", params)
        check(
            r["model"] == model
            and r["modelProvider"] == name
            and r.get("isolatedDynamicTools")
            and not r.get("instructionSources")
            and r["thread"].get("ephemeral")
            and not r["sandbox"].get("networkAccess"),
            "线程隔离或模型身份不符",
        )
        self.thread = r["thread"]["id"]
        t.runtime.update(
            model=model,
            effort=effort,
            provider=name,
            isolatedDynamicTools=True,
            ephemeral=True,
            instructionSources=[],
            networkAccess=False,
            thread_sha256=digest(self.thread),
            codex=subprocess.check_output([self.exe, "--version"], text=True).strip(),
            rua=version("uni-robot-agent"),
            mujoco=version("mujoco"),
        )
        t.record("start", thread=t.runtime["thread_sha256"], pinned=digest(t.config))

    def tool(self, obj):
        t = self.trial
        p = obj["params"]
        key = p.get("callId")
        check(
            p["threadId"] == self.thread
            and key
            and key not in self.calls
            and not p.get("namespace"),
            "动作线程不符",
        )
        if t.env.closed:
            raise d.Limit()
        self.calls.append(key)
        args = p["arguments"]
        if isinstance(args, str):
            args = json.loads(args, object_pairs_hook=host.unique)
        out = {"tool": p["tool"], "args": args}
        req = host.request(d.compact(out), t.env.tools)
        if req is None:
            data = t.env.step("", {})
        else:
            r = self.tools.call(req["tool"], req["args"], timeout=100)
            check(r.success and isinstance(r.obs, dict), "SDK工具失败")
            data = r.obs
        check(set(data) <= host.REPLY_FIELDS[t.row["task"]], "反馈字段不符")
        host.verify_public(data)
        t.steps.append(
            dict(**out, id=key, reply=data, request=req, end=time.monotonic() - t.begin)
        )
        t.record("exchange", **t.steps[-1])
        self.send(
            {
                "id": obj["id"],
                "result": {
                    "success": data["status"]
                    not in ("invalid", "closed", "over_budget"),
                    "contentItems": [{"type": "inputText", "text": d.compact(data)}],
                },
            }
        )

    def play(self):
        t = self.trial
        model, effort, name = t.engine
        inputs = [{"type": "text", "text": t.prompt, "text_elements": []}]
        if "image" in t.env.public:
            inputs.append({"type": "image", "url": t.env.public["image"]})
        check_pins(t)
        try:
            self.request(
                "turn/start",
                {
                    "threadId": self.thread,
                    "model": model,
                    "effort": effort,
                    "summary": "none",
                    "input": inputs,
                },
            )
            self.wait()
        except d.Limit:
            t.record("after_close")
        if t.issue:
            raise Failure(t.issue)
        if name == "openai":
            m = t.runtime.get("tokens") or {}
            check(bool(m.get("totalTokens")), "未获得Codex用量")
            t.metrics = [
                {
                    "model": model,
                    "effort": effort,
                    "input": m["inputTokens"],
                    "output": m["outputTokens"],
                    "cached": m.get("cachedInputTokens", 0),
                    "total": m["totalTokens"],
                }
            ]
        else:
            check(bool(t.metrics), "缺少服务用量")
        t.record("metered", metrics=t.metrics, runtime=t.runtime)


class Local(Shared, d.Client):
    pass


class Remote(Shared, KimiClient):
    pass
