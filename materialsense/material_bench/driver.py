"""Run isolated Codex episodes and preserve auditable application-level I/O."""

import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

import jsonschema
from uni_robot_agent import Session, SessionConfig, integrations

from live.match import EFFORT, MODEL, write_json
from live.policy import Codex
from material_bench.prepare import fingerprints
from material_bench.spec import BASE, COST, GUIDE, public

HERE = Path(__file__).resolve().parent
if str(HERE) not in integrations.__path__:
    integrations.__path__.append(str(HERE))


def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image_url(path):
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode(
        "ascii"
    )


def compact(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False)


class Trial:
    def __init__(self, root, pair, rig):
        self.case, self.ref = pair["case"], pair["ref"]
        self.path = root / self.case["id"]
        self.path.mkdir()
        self.rig = rig
        self.t0 = time.monotonic()
        self.started = now()
        self.steps = []
        self.events = []
        self.runtime = {}
        self.message = ""
        self.submission = self.fault = self.result = None
        self.bridge = SimpleNamespace(cancelled=threading.Event())
        self.left = self.case["budget"]
        self.prompt = public(self.case, self.ref["readings"])
        self.config = {
            "base": BASE,
            "developer": GUIDE,
            "prompt": self.prompt,
            "tools": [],
        }
        self.status = "setup"
        self.nslide = 0
        self.history = []
        self.save()

    def elapsed(self):
        return round(time.monotonic() - self.t0, 3)

    def record(self, event, **data):
        self.events.append(dict(event=event, t=self.elapsed(), **data))

    def wire(self, kind, data):
        with (self.path / "wire.jsonl").open("a") as f:
            f.write(compact({"t": self.elapsed(), "type": kind, "data": data}) + "\n")

    def save(self):
        write_json(
            self.path / "trace.json",
            dict(
                id=self.case["id"],
                family=self.case["family"],
                block=self.case["block"],
                budget=self.case["budget"],
                task=self.case["task"],
                status=self.status,
                started=self.started,
                duration=self.elapsed(),
                config=self.config,
                steps=self.steps,
                events=self.events,
                runtime=self.runtime,
                message=self.message,
                grade=self.result if self.status == "done" else None,
            ),
        )

    def robot(self, cmd, **params):
        self.rig.stdin.write(
            compact(dict(cmd=cmd, folder=str(self.path), **params)) + "\n"
        )
        self.rig.stdin.flush()
        line = self.rig.stdout.readline()
        if not line:
            raise RuntimeError("MuJoCo process stopped")
        return json.loads(line)

    def call(self, name, **args):
        step = self.steps[-1]
        if self.submission:
            return {"status": "closed"}
        if name == "observe":
            return {
                "status": "history",
                "remaining": self.left,
                "measurements": list(self.history),
            }
        if name == "submit":
            self.submission = args
            return {
                "status": "sealed",
                "answer": args["answer"],
                "remaining": self.left,
            }
        if self.left < COST[name]:
            return {"status": "over_budget", "remaining": self.left}
        site = self.case["sites"][args["site"]]
        index = len(self.steps)
        obs, trace = self.robot("motion", index=index, mode=name, site=site)
        self.left -= COST[name]
        self.nslide += name == "slide"
        status = "measured"
        if name == "slide" and self.nslide == self.case.get("drop_at"):
            obs["tangent_N"] = None
            status = "missing_tangent"
        step.update(
            cost=COST[name],
            series=trace,
            video=f"{index:02d}.mp4",
            csv=f"{index:02d}-{name}-{site[0]}.csv",
            jpg=f"{index:02d}.jpg",
        )
        step["image_digest"] = digest(self.path / step["jpg"])
        data = dict(
            status=status, site=args["site"], mode=name, **obs, remaining=self.left
        )
        self.history.append(data)
        return data


class Limit(Exception):
    pass


class Client(Codex):
    def tool(self, obj):
        t = self.trial
        p = obj["params"]
        name, key = p["tool"], p.get("callId")
        if (
            p["threadId"] != self.thread
            or not key
            or key in self.calls
            or p.get("namespace")
        ):
            raise RuntimeError("Unexpected RPC envelope")
        if len(self.calls) >= 20:
            raise Limit()
        self.calls.append(key)
        args = p["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        t.wire("call", obj)
        step = {
            "t": t.elapsed(),
            "tool": name,
            "id": key,
            "args": args,
            "before": t.left,
            "cost": 0,
        }
        t.steps.append(step)
        t.status = "acting"
        t.save()
        data = {"status": "invalid", "remaining": t.left}
        if name in self.schemas and self.schemas[name].is_valid(args):
            output = self.tools.call(name, args, timeout=100)
            if t.fault:
                raise t.fault
            if output.success:
                data = output.obs
        content = [{"type": "inputText", "text": compact(data)}]
        if step.get("jpg"):
            content.append(
                {"type": "inputImage", "imageUrl": image_url(t.path / step["jpg"])}
            )
        response = {
            "id": obj["id"],
            "result": {
                "success": data["status"] not in ("invalid", "closed", "over_budget"),
                "contentItems": content,
            },
        }
        t.wire("reply", response)
        self.send(response)
        step.update(reply=data, end=t.elapsed())
        t.status = "deciding"
        t.save()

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
        models = self.request("model/list", {"limit": 100})["data"]
        if not any(
            m["id"] == MODEL
            and any(
                e["reasoningEffort"] == EFFORT for e in m["supportedReasoningEfforts"]
            )
            for m in models
        ):
            raise RuntimeError("Model or effort unavailable")
        t = self.trial
        dynamic = [
            {
                "type": "function",
                "name": s["name"],
                "description": s["description"],
                "inputSchema": s["input_schema"],
                "deferLoading": False,
            }
            for s in tools.list()
        ]
        self.schemas = {
            s["name"]: jsonschema.Draft202012Validator(s["inputSchema"])
            for s in dynamic
        }
        assert sorted(self.schemas) == sorted(["observe", *t.case["modes"], "submit"])
        t.config["tools"] = dynamic
        params = dict(
            model=MODEL,
            allowProviderModelFallback=False,
            ephemeral=True,
            isolatedDynamicTools=True,
            cwd=self.work,
            approvalPolicy="never",
            environments=[],
            sandbox="read-only",
            baseInstructions=BASE,
            developerInstructions=GUIDE,
            dynamicTools=dynamic,
        )
        t.wire("thread/start", {**params, "cwd": "<empty-temporary-directory>"})
        r = self.request("thread/start", params)
        if (
            r["model"] != MODEL
            or r["modelProvider"] != "openai"
            or not r.get("isolatedDynamicTools")
            or r.get("instructionSources")
            or not r["thread"].get("ephemeral")
            or r["sandbox"].get("networkAccess")
        ):
            raise RuntimeError("Model identity or isolation check failed")
        self.thread = r["thread"]["id"]
        t.runtime.update(
            model=r["model"],
            provider=r["modelProvider"],
            effort=EFFORT,
            isolatedDynamicTools=True,
            ephemeral=True,
            codex=subprocess.check_output([self.exe, "--version"], text=True).strip(),
            rua=version("uni-robot-agent"),
            mujoco=version("mujoco"),
        )
        t.status = "deciding"
        t.save()

    def play(self):
        t = self.trial
        inputs = [{"type": "text", "text": t.prompt, "text_elements": []}]
        if t.config.get("board"):
            inputs.append({"type": "image", "url": image_url(t.path / "board.jpg")})
        params = {
            "threadId": self.thread,
            "model": MODEL,
            "effort": EFFORT,
            "summary": "none",
            "input": inputs,
        }
        t.wire("turn/start", params)
        try:
            self.request("turn/start", params)
            self.wait()
        except Limit:
            t.record("call_limit")
        t.runtime["calls"] = len(t.steps)
        t.wire("final", {"text": t.message})


def execute(t):
    if t.case["family"] != "table":
        t.robot("setup", case=t.case)
        t.config.update(board="board.jpg", board_digest=digest(t.path / "board.jpg"))
    adapter = integrations.load_integration("adapter")
    adapter.active_trial = t
    cfg = SessionConfig(
        integration="adapter",
        instruction=t.prompt,
        output_dir=t.path / "uni",
        env_url="http://in-process.invalid",
        no_sam3=True,
        tool_return_mode="immediate",
        resource_scheduling="global-serial",
        telemetry="off",
    )
    with Session(cfg) as session:
        with tempfile.TemporaryDirectory(prefix="ms-trial-") as work:
            client = Client(t, work)
            try:
                client.start(session.tools)
                client.play()
            finally:
                client.close()
        result = session.finish()
        assert t.result is not None and t.result["correct"] == result.task_success
    t.status = "done"
    t.save()
    print(
        t.case["id"], t.result["submitted"], t.result["score"], t.elapsed(), flush=True
    )


def run(root, ids):
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest["files"] != fingerprints() or manifest["case_digest"] != digest(
        root / "private.json"
    ):
        raise RuntimeError("Protocol has changed since freeze")
    cases = json.loads((root / "private.json").read_text())["trials"]
    rig = subprocess.Popen(
        [sys.executable, "-m", "material_bench.rig"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        for name in ids:
            t = Trial(root, cases[name], rig)
            try:
                execute(t)
            except BaseException as e:
                t.status = "error"
                t.record("infrastructure", reason=type(e).__name__)
                t.save()
                raise
    finally:
        rig.stdin.close()
        try:
            rig.wait(timeout=8)
        except subprocess.TimeoutExpired:
            rig.terminate()
            rig.wait()


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), sys.argv[2:])
