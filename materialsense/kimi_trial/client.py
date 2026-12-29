"""Ephemeral Codex app-server profile plus an in-memory, single-episode Responses relay."""

import http.server
import json
import os
import queue
import random
import secrets
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import httpx
import jsonschema

from materials_v2.run import d

from .connect import HOSTS
from .isolation import Failure, Gate, ReplayGate, check_pins
from .neutral import digest, dynamic_tools

MODEL = "kimi-k3.1-pro"
EFFORT = "high"


def settings(t):
    return getattr(t, "engine", (MODEL, EFFORT, "moonshot"))


def request_body(body, t):
    model, effort, name = settings(t)
    if body.get("model") != model or body.get("stream") is not True:
        raise Failure("模型标识或流式设置不匹配")
    if isinstance(t.gate, ReplayGate):
        history, photos = t.gate.restore(body, t)
        body = {**body, "input": history}
    else:
        photos = t.gate.verify(body, t)
    result = {k: body[k] for k in ("model", "input", "tools", "stream")}
    result["reasoning"] = {"effort": effort}
    result["store"] = False
    result["parallel_tool_calls"] = False
    if name == "moonshot":
        result["include"] = ["reasoning.encrypted_content"]
    return result, photos


def provider(url, key):
    if url not in HOSTS.values() and url != "https://api.deepseek.com":
        raise Failure("未知站点")

    def one(body):
        with (
            httpx.Client(
                follow_redirects=False, timeout=httpx.Timeout(230, connect=20)
            ) as http,
            http.stream(
                "POST",
                url + "/responses",
                json=body,
                headers={
                    "Authorization": "Bearer " + key,
                    "Accept": "text/event-stream",
                },
            ) as res,
        ):
            if res.status_code != 200:
                raw = res.read()
                try:
                    info = json.loads(raw)["error"]
                    # Never propagate raw error contents, which could echo an authorization header.
                    hints = [
                        k
                        for k in (
                            "tools",
                            "store",
                            "effort",
                            "reasoning",
                            "encrypted_content",
                            "include",
                            "parallel_tool_calls",
                            "input_image",
                            "developer",
                            "function_call",
                            "image_url",
                            "unsupported",
                            "balance",
                            "rate_limit",
                            "invalid_api_key",
                            "stream",
                        )
                        if k in str(info).lower()
                    ]
                    msg = " ".join(hints)
                except (ValueError, KeyError, TypeError):
                    msg = ""
                raise Failure("接口 HTTP " + str(res.status_code) + " " + msg)
            yield from res.iter_lines()

    def send(body):
        for retry in range(5):
            try:
                yield from one(body)
                return
            except Failure as e:
                if retry == 4 or not any(
                    str(e).startswith("接口 HTTP " + str(c))
                    for c in [429, 502, 503, 504]
                ):
                    raise
                time.sleep(min(45, (2**retry) * 4) + random.random() * 3)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if retry == 4:
                    raise
                time.sleep(3 + retry * 2)

    return send


@contextmanager
def relay(trial, send):
    token = secrets.token_urlsafe(30)
    trial.metrics = []
    trial.issue = None
    model, effort, name = settings(trial)
    trial.gate = getattr(
        trial, "gate_type", ReplayGate if name == "deepseek" else Gate
    )()

    class Local(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            t = trial
            if self.path != "/v1/responses" or not secrets.compare_digest(
                self.headers.get("Authorization", ""), "Bearer " + token
            ):
                self.send_error(403)
                return
            started = False
            try:
                n = int(self.headers["content-length"])
                if not 0 < n < 16 * 1024 * 1024:
                    raise Failure("请求长度异常")
                payload = json.loads(self.rfile.read(n))
                if hasattr(t, "debug"):
                    t.debug(payload)
                out, photos = request_body(payload, t)
                if len(t.metrics) >= 21:
                    raise Failure("超过单次调用上限")
                t.gate.record(t, out)
                begin = time.monotonic()
                completed = False
                for line in send(out):
                    if not started:
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        started = True
                    if line.startswith("data:") and line[5:].strip() not in (
                        "[DONE]",
                        "",
                    ):
                        event = json.loads(line[5:].strip())
                        if event.get("type") == "response.output_item.done":
                            t.gate.received(event["item"])
                            if isinstance(t.gate, ReplayGate):
                                t.gate.on_done(event["item"])
                        if event.get("type") in (
                            "response.created",
                            "response.completed",
                            "response.done",
                        ):
                            resp = event["response"]
                            if resp.get("model") and resp["model"] not in (
                                model,
                                "deepseek-v4.1-flash-1214"
                                if name == "deepseek"
                                else model,
                            ):
                                raise Failure("服务返回型号与设置不同")
                            if event["type"] == "response.completed":
                                for item in resp.get("output") or []:
                                    t.gate.received(item)
                                if isinstance(t.gate, ReplayGate):
                                    t.gate.complete(resp)
                                usage = resp["usage"]
                                if not resp.get("model"):
                                    raise Failure("未能核实返回型号")
                                t.metrics.append(
                                    {
                                        "model": resp["model"],
                                        "effort": effort,
                                        "images": photos,
                                        "seconds": round(time.monotonic() - begin, 3),
                                        "input": usage["input_tokens"],
                                        "output": usage["output_tokens"],
                                        "cached": (
                                            usage.get("input_tokens_details") or {}
                                        ).get("cached_tokens", 0)
                                        or 0,
                                        "total": usage["total_tokens"],
                                    }
                                )
                                if hasattr(t, "engine"):
                                    with (t.path / "usage.jsonl").open("a") as file:
                                        file.write(json.dumps(t.metrics[-1]) + "\n")
                                completed = True
                    self.wfile.write((line + "\n").encode())
                    self.wfile.flush()
                if not completed:
                    raise Failure("模型响应未完整结束")
            except (BrokenPipeError, ConnectionResetError):
                if not t.metrics:
                    t.issue = "Codex 连接中断"
            except Exception as exc:  # noqa: BLE001 -- never forward provider details to a local client
                t.issue = (
                    str(exc)
                    if isinstance(exc, Failure)
                    else "请求失败 " + type(exc).__name__
                )
                if not started:
                    self.send_error(400, "Provider failed")

    class Server(http.server.ThreadingHTTPServer):
        def handle_error(self, *args):
            pass

    with Server(("127.0.0.1", 0), Local) as srv:
        thread = threading.Thread(
            target=srv.serve_forever, kwargs={"poll_interval": 0.04}, daemon=True
        )
        thread.start()
        try:
            yield srv.server_port, token
        finally:
            srv.shutdown()
            thread.join(1)


class KimiClient(d.Client):
    def __init__(self, t, work, port, token):
        self.trial = t
        model, effort, name = settings(t)
        self.exe = shutil.which("codex")
        home = Path(work) / "profile"
        home.mkdir(mode=0o700)
        empty = Path(work) / "empty"
        empty.mkdir(mode=0o700)
        self.work = str(empty)
        self.incoming = queue.Queue()
        self.seq = 0
        self.deadline = time.monotonic() + 720
        self.thread = self.tools = None
        self.calls = []
        (home / "config.toml").write_text(f'''
model = "{model}"
model_provider = "{name}"
model_reasoning_effort = "{effort}"
[model_providers.{name}]
name = "{name}"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
env_key = "LOCAL_TRIAL_TOKEN"
request_max_retries = 0
stream_max_retries = 0
supports_websockets = false
[analytics]
enabled = false
[history]
persistence = "none"
''')
        env = {
            k: os.environ[k]
            for k in ["HOME", "LANG", "PATH", "TMPDIR"]
            if k in os.environ
        }
        env.update(
            NO_PROXY="localhost,127.0.0.1,::1",
            no_proxy="localhost,127.0.0.1,::1",
            CODEX_HOME=str(home),
            LOCAL_TRIAL_TOKEN=token,
        )
        self.server = subprocess.Popen(
            [self.exe, "app-server", "--stdio"],
            cwd=self.work,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=1,
            encoding="utf-8",
            env=env,
        )
        threading.Thread(target=self._reader, daemon=True).start()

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
        dynamic = dynamic_tools(tools)
        self.schemas = {
            s["name"]: jsonschema.Draft202012Validator(s["inputSchema"])
            for s in dynamic
        }
        t = self.trial
        model, effort, name = settings(t)
        t.config["tools"] = dynamic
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
            "baseInstructions": d.BASE,
            "developerInstructions": d.GUIDE,
            "dynamicTools": dynamic,
        }
        t.wire("thread/start", {**params, "cwd": "<empty-temporary-directory>"})
        r = self.request("thread/start", params)
        if (
            r["model"] != model
            or r["modelProvider"] != name
            or not r.get("isolatedDynamicTools")
            or r.get("instructionSources")
            or not r["thread"].get("ephemeral")
            or r["sandbox"].get("networkAccess")
        ):
            raise Failure("隔离或模型身份核验失败")
        self.thread = r["thread"]["id"]
        t.runtime["thread_sha256"] = digest(self.thread)
        t.runtime.update(
            model=model,
            effort=effort,
            provider=name,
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
        model, effort, _name = settings(t)
        params = {
            "threadId": self.thread,
            "model": model,
            "effort": effort,
            "summary": "none",
            "input": [
                {"type": "text", "text": t.prompt, "text_elements": []},
                {"type": "image", "url": d.image_url(t.path / "board.jpg")},
            ],
        }
        t.wire("turn/start", params)
        try:
            self.request("turn/start", params)
            self.wait()
        except d.Limit:
            t.record("call_limit")
        if t.issue:
            raise Failure(t.issue)
        t.runtime["calls"] = len(t.steps)
        t.runtime["requests"] = t.metrics
        if not t.metrics:
            raise Failure("模型未返回用量")
        t.runtime["codexUsage"] = t.runtime.get("tokens")
        t.runtime["tokens"] = {
            k + "Tokens": sum(x[k] for x in t.metrics)
            for k in ["total", "input", "output"]
        }
        t.runtime["tokens"]["cachedInputTokens"] = sum(x["cached"] for x in t.metrics)
        t.wire("final", {"text": t.message})
