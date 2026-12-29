"""Codex App Server dynamic tools backed exclusively by uni-robot-agent's ToolClient."""

import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from importlib.metadata import version
from pathlib import Path

from uni_robot_agent import Session, SessionConfig, integrations

from live.match import EFFORT, GUIDANCE, HELP, MODEL, TASK, write_json

HERE = Path(__file__).resolve().parent
if str(HERE) not in integrations.__path__:
    integrations.__path__.append(str(HERE))


class Codex:
    def __init__(self, trial, work):
        self.trial = trial
        self.work = str(work)
        self.exe = shutil.which("codex")
        if not self.exe:
            raise RuntimeError("No local Codex executable")
        self.incoming = queue.Queue()
        self.seq = 0
        self.deadline = time.monotonic() + 720
        self.thread = None
        self.tools = None
        self.calls = []
        self.server = subprocess.Popen(
            [self.exe, "app-server", "--stdio"],
            cwd=work,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=1,
            encoding="utf-8",
            env={
                k: os.environ[k]
                for k in ["HOME", "PATH", "LANG", "TMPDIR", "CODEX_HOME"]
                if k in os.environ
            },
        )
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for line in self.server.stdout:
                obj = json.loads(line)
                if (
                    obj.get("method")
                    in {
                        "turn/completed",
                        "error",
                        "model/rerouted",
                        "thread/tokenUsage/updated",
                        "item/completed",
                    }
                    or "id" in obj
                ):
                    self.incoming.put(obj)
        finally:
            self.incoming.put(None)

    def send(self, payload):
        self.server.stdin.write(
            json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n"
        )
        self.server.stdin.flush()

    def request(self, method, params):
        self.seq += 1
        self.send({"id": self.seq, "method": method, "params": params})
        return self.wait(self.seq)

    def tool(self, obj):
        p = obj["params"]
        name = p["tool"]
        key = p.get("callId")
        if (
            p["threadId"] != self.thread
            or name not in HELP
            or p.get("namespace")
            or not key
            or key in self.calls
            or len(self.calls) >= 24
        ):
            raise RuntimeError("Invalid or repeated tool request")
        self.calls.append(key)
        args = p["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        if not isinstance(args, dict):
            raise TypeError("Tool arguments must be an object")
        self.trial.record("tool_call", tool=name, call_id=key, turn_id=p.get("turnId"))
        output = self.tools.call(name, args, timeout=100)
        if getattr(self.trial, "fault", None):
            raise self.trial.fault
        data = (
            output.obs
            if output.success
            else {"status": "invalid_parameters", "help": HELP[name]}
        )
        if not isinstance(data, dict):
            raise TypeError("Unexpected robot response")
        if not output.success:
            self.trial.record("rejected", tool=name)
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False)
        content = {
            "success": bool(output.success),
            "contentItems": [{"type": "inputText", "text": payload}],
        }
        if p.get("supportedResultFormat") == "structuredContent":
            content = {"success": True, "structuredContent": data}
        self.send({"id": obj["id"], "result": content})

    def wait(self, reply_id=None):
        until = min(
            self.deadline, time.monotonic() + (60 if reply_id is not None else 720)
        )
        while time.monotonic() < until and not self.trial.bridge.cancelled.is_set():
            try:
                obj = self.incoming.get(timeout=0.3)
            except queue.Empty:
                continue
            if obj is None:
                raise RuntimeError("Codex connection ended")
            method = obj.get("method", "")
            p = obj.get("params", {})
            if method and "id" in obj:
                if method != "item/tool/call":
                    self.send(
                        {
                            "id": obj["id"],
                            "error": {
                                "code": -32601,
                                "message": "No additional tools available",
                            },
                        }
                    )
                else:
                    self.tool(obj)
                continue
            if reply_id is not None and obj.get("id") == reply_id:
                if "error" in obj:
                    raise RuntimeError(
                        str(obj["error"].get("message", "Server error"))[:300]
                    )
                return obj["result"]
            if method == "model/rerouted":
                raise RuntimeError("Model changed by server; trial stopped")
            if method == "error":
                if p.get("willRetry"):
                    self.trial.record("network_retry")
                else:
                    raise RuntimeError(
                        p.get("error", {}).get("message", "Codex error")[:300]
                    )
            if method == "thread/tokenUsage/updated":
                self.trial.runtime["tokens"] = p["tokenUsage"].get("total")
            if method == "item/completed":
                item = p.get("item", {})
                if item.get("type") == "agentMessage" and self.trial.submission:
                    self.trial.message = item.get("text", "")[:600]
            if method == "turn/completed":
                t = p["turn"]
                self.trial.record(
                    "turn",
                    status=t["status"],
                    turn_id=t["id"],
                    duration_ms=t.get("durationMs"),
                )
                if t["status"] != "completed":
                    raise RuntimeError(
                        str((t.get("error") or {}).get("message", "Turn interrupted"))[
                            :300
                        ]
                    )
                return t["status"]
        raise TimeoutError("Run stopped or timed out")

    def start(self, tools):
        self.tools = tools
        self.request(
            "initialize",
            {
                "clientInfo": {
                    "name": "tactile_rua",
                    "title": "Material inspection",
                    "version": "1.0",
                },
                "capabilities": {"experimentalApi": True},
            },
        )
        self.send({"method": "initialized", "params": {}})
        models = self.request("model/list", {"limit": 100})["data"]
        if not any(
            m["id"] == MODEL
            and any(
                e["reasoningEffort"] == EFFORT for e in m["supportedReasoningEfforts"]
            )
            for m in models
        ):
            raise RuntimeError("Requested Codex model or effort unavailable")
        dynamic = [
            {
                "type": "function",
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t["input_schema"],
                "deferLoading": False,
            }
            for t in tools.list()
        ]
        if sorted(t["name"] for t in dynamic) != sorted(HELP):
            raise RuntimeError("Unexpected tool list")
        r = self.request(
            "thread/start",
            {
                "model": MODEL,
                "allowProviderModelFallback": False,
                "ephemeral": True,
                "isolatedDynamicTools": True,
                "cwd": self.work,
                "approvalPolicy": "never",
                "environments": [],
                "sandbox": "read-only",
                "baseInstructions": "你是材料实验员，只能通过提供的工具操控仿真机械臂和灵巧手，依据公开读数独立决定操作。",
                "developerInstructions": GUIDANCE,
                "dynamicTools": dynamic,
            },
        )
        if (
            r.get("model") != MODEL
            or r.get("modelProvider") != "openai"
            or not r.get("isolatedDynamicTools")
            or r.get("instructionSources")
            or not r["thread"].get("ephemeral")
            or r["sandbox"].get("networkAccess")
        ):
            raise RuntimeError("Model identity or workspace isolation check failed")
        self.thread = r["thread"]["id"]
        self.trial.runtime.update(
            {
                "model": r["model"],
                "provider": r["modelProvider"],
                "effort": EFFORT,
                "isolatedDynamicTools": True,
                "ephemeral": True,
                "tools": [t["name"] for t in dynamic],
                "codex": subprocess.check_output(
                    [self.exe, "--version"], text=True
                ).strip(),
                "uni-robot-agent": version("uni-robot-agent"),
                "mujoco": version("mujoco"),
            }
        )
        self.trial.record("runtime", **self.trial.runtime)
        write_json(self.trial.path / "runtime.json", self.trial.runtime)
        self.trial.bridge.ask("ready", None)

    def play(self):
        for instruction in [TASK, "请在当前局继续使用工具，并在结束时用 submit 作答。"]:
            self.request(
                "turn/start",
                {
                    "threadId": self.thread,
                    "model": MODEL,
                    "effort": EFFORT,
                    "summary": "none",
                    "input": [
                        {"type": "text", "text": instruction, "text_elements": []}
                    ],
                },
            )
            self.wait()
            if self.trial.submission:
                break
        if not self.trial.submission:
            raise RuntimeError("No sealed answer")
        self.trial.runtime["dynamic_calls"] = len(self.calls)
        write_json(self.trial.path / "runtime.json", self.trial.runtime)
        (self.trial.path / "answer.txt").write_text(self.trial.message + "\n")

    def close(self):
        self.server.stdin.close()
        try:
            self.server.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.server.terminate()
            try:
                self.server.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait()
        self.server.stdout.close()


def run_policy(trial, dry=False):
    adapter = integrations.load_integration("inspection_adapter")
    adapter.active_trial = trial
    cfg = SessionConfig(
        integration="inspection_adapter",
        instruction=TASK,
        output_dir=trial.path / "uni",
        env_url="http://in-process.invalid",
        no_sam3=True,
        tool_return_mode="immediate",
        resource_scheduling="global-serial",
        telemetry="off",
    )
    with Session(cfg) as session:
        if sorted(s["name"] for s in session.tools.list()) != sorted(HELP):
            raise RuntimeError("Invalid SDK tools")
        with tempfile.TemporaryDirectory(prefix="tactile-codex-") as work:
            client = Codex(trial, work)
            try:
                client.start(session.tools)
                if dry:
                    from live.selftest import test_driver

                    test_driver(session.tools)
                else:
                    client.play()
            finally:
                client.close()
        trial.bridge.ask("audit", None)
        result = session.finish()
        if trial.result is None or trial.result["correct"] != result.task_success:
            raise RuntimeError("SDK verdict could not be verified")
    trial.record(
        "finish", correct=trial.result["correct"], submitted=trial.result["submitted"]
    )
