"""No-inference check: a scripted policy calls the local Codex app server's MCP interface."""

import json
import os
import selectors
import shutil
import subprocess
import tempfile
from pathlib import Path

from .codex_run import preflight, setup
from .game import ARGS, store


class Harness:
    def __init__(self, exe, work, env):
        self.process = subprocess.Popen(
            [exe, "app-server", "--stdio", "--strict-config"],
            cwd=work,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        self.selector = selectors.DefaultSelector()
        self.selector.register(self.process.stdout, selectors.EVENT_READ)
        self.buffer = b""
        self.idx = 0

    def rpc(self, method, params, notify=False):
        self.idx += 1
        request = {"method": method, "params": params}
        if not notify:
            request["id"] = self.idx
        self.process.stdin.write(json.dumps(request).encode() + b"\n")
        if notify:
            return
        while True:
            if b"\n" not in self.buffer:
                if not self.selector.select(40):
                    raise TimeoutError(method)
                data = os.read(self.process.stdout.fileno(), 65536)
                if not data:
                    raise RuntimeError(f"Codex app server stopped at {method}")
                self.buffer += data
                continue
            line, self.buffer = self.buffer.split(b"\n", 1)
            msg = json.loads(line)
            if msg.get("id") != self.idx:
                continue
            if "error" in msg:
                raise RuntimeError(str(msg["error"])[:400])
            return msg["result"]

    def connect(self, work):
        self.rpc(
            "initialize",
            {
                "clientInfo": {
                    "name": "tactile_demo",
                    "title": "Tactile Demo",
                    "version": "1.0",
                },
                "capabilities": {"experimentalApi": True},
            },
        )
        self.rpc("initialized", {}, True)
        reply = self.rpc(
            "thread/start",
            {"cwd": str(work), "ephemeral": True, "approvalPolicy": "never"},
        )
        self.thread = reply["thread"]["id"]
        items = self.rpc(
            "mcpServerStatus/list", {"detail": "full", "threadId": self.thread}
        )["data"]
        print("MCP catalog", [(s["name"], list(s["tools"])) for s in items], flush=True)
        assert (
            len(items) == 1
            and items[0]["name"] == "tactile"
            and set(items[0]["tools"]) == set(ARGS)
        )
        assert not items[0]["resources"] and not items[0]["resourceTemplates"]

    def call(self, tool, **kwargs):
        response = self.rpc(
            "mcpServer/tool/call",
            {
                "threadId": self.thread,
                "server": "tactile",
                "tool": tool,
                "arguments": kwargs,
            },
        )
        if response.get("isError"):
            raise RuntimeError(f"Tool error: {tool}")
        return json.loads(response["content"][0]["text"])

    def close(self):
        self.selector.close()
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)
        self.process.stdout.close()


def run():
    exe = shutil.which("codex")
    with tempfile.TemporaryDirectory(
        prefix="tactile-check-", dir=Path.home() / "Library/Caches"
    ) as t:
        tmp = Path(t).resolve()
        private = tmp / "trial"
        work, env = setup(tmp, private, None)
        preflight(exe, work, env)
        client = Harness(exe, work, env)
        try:
            client.connect(work)
            task = client.call("observe")
            readings = []
            for slot in task["slots"]:
                readings.append(
                    client.call("press", sample=slot, finger="index", force_N=2)
                )
            candidates = sorted(
                readings, key=lambda r: r["compression_mm"], reverse=True
            )[:2]
            slides = [
                client.call("slide", sample=r["sample"], finger="index", force_N=2)
                for r in candidates
            ]
            choice = max(slides, key=lambda r: r["slide_tangent_N"])["sample"]
            receipt = client.call("submit", sample=choice)
            assert (
                set(receipt) == {"status", "submitted", "remaining"}
                and receipt["status"] == "sealed"
            )
            assert client.call("submit", sample=choice) == {"status": "closed"}
        finally:
            client.close()
        grade = json.loads((private / "grade.json").read_text())
        result = {
            "policy": "scripted baseline via Codex app-server. No model inference.",
            "task": task["task"],
            "observations": readings + slides,
            "receipt": receipt,
            "post_run_evaluation": grade,
        }
        store(Path(__file__).parent / "demo_result.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        assert grade["correct"] and grade["spent"] == 12


if __name__ == "__main__":
    run()
