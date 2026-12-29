"""Host-owned one-shot trial. Only JSON opening/receipt objects go to stdout."""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import jsonschema
from uni_robot_agent import Session, SessionConfig, integrations

from .bank import ARMS, LEVELS, digest, make
from .carry import CASES, FAULTS, CarryEnv
from .core import Episode, finite


class Trial:
    def __init__(self, cfg):
        self.carry = cfg.key in CASES
        if self.carry:
            if cfg.level != "L3" or cfg.split != "dev" or cfg.arm != "VMT":
                raise ValueError("D7 requires L3 and uses its own condition flags")
            self.env = CarryEnv(
                cfg.key, cfg.fault, not cfg.hide_force, not cfg.hide_pose, cfg.sign
            )
            self.public = dict(self.env.opening(), tools=self.env.tools())
        else:
            if cfg.hide_force or cfg.hide_pose or cfg.fault != "clean" or cfg.sign != 1:
                raise ValueError("D7 flags on a probe")
            self.env = Episode(make(cfg.split)[cfg.key], cfg.level, cfg.arm, cfg.split)
            self.public = self.env.opening()
        self.tools = self.public["tools"]
        self.grade = self.success = None
        self.closed = False
        self.calls = 0

    def step(self, name, args):
        self.calls += 1
        if self.carry:
            obs = self.env.step(args if name else {})
        else:
            obs = self.env.step(name, args)
        self.sealed = obs["status"] == "sealed"
        self.closed = (
            self.sealed or self.calls >= 14 or (not self.carry and self.env.closed)
        )
        return obs

    def finalize(self):
        if self.carry:
            self.grade = (
                self.env.grade()
                if self.sealed
                else {"success": False, "reason": "未提交"}
            )
            self.success = self.grade["success"]
        else:
            self.grade = self.env.assess()
            self.success = bool(self.grade["strict"])


def parse(line, tools):
    # Envelope metadata is for auditing only. It never changes the environment schema.
    try:
        req = json.loads(line)
        if not isinstance(req, dict) or set(req) - {"tool", "args", "basis", "intent"}:
            return None
        for k in ("basis", "intent"):
            if k in req and (
                not isinstance(req[k], str) or not 1 <= len(req[k]) <= 300
            ):
                return None
        spec = tools[req["tool"]]["input_schema"]
        if finite(req) and jsonschema.Draft202012Validator(spec).is_valid(req["args"]):
            json.dumps(req, ensure_ascii=False).encode()
            return req
    except (KeyError, ValueError, TypeError, RecursionError, OverflowError):
        pass
    return None


def run(cfg, output):
    t = Trial(cfg)
    package = str(Path(__file__).resolve().parent)
    if package not in integrations.__path__:
        integrations.__path__.append(package)
    adapter = integrations.load_integration("v3_adapter")
    trace = []
    with tempfile.TemporaryDirectory(prefix="materials-v3-") as tmp:
        sc = SessionConfig(
            integration="v3_adapter",
            instruction=t.public.get("instruction") or t.public["task"],
            output_dir=Path(tmp) / "uni",
            env_url="http://in-process.invalid",
            no_sam3=True,
            tool_return_mode="immediate",
            resource_scheduling="global-serial",
            telemetry="off",
        )
        adapter.active = t
        try:
            with Session(sc) as session:
                output(t.public)
                while not t.closed:
                    line = sys.stdin.buffer.readline(65537)
                    if not line or len(line) > 65536:
                        return 2
                    req = parse(line, t.tools)
                    if req is None:
                        obs = t.step("", {})
                    else:
                        reply = session.tools.call(
                            req["tool"], req["args"], timeout=100
                        )
                        if not reply.success or not isinstance(reply.obs, dict):
                            raise RuntimeError("tool execution failed")
                        obs = reply.obs
                    trace.append({"request": req, "reply": obs})
                    output(obs)
                outcome = session.finish()
                if not outcome.accepted or outcome.task_success != t.success:
                    raise RuntimeError("inconsistent outcome")
        finally:
            adapter.active = None
    private = {
        "config": {k: v for k, v in vars(cfg).items() if k != "judge"},
        "protocol_sha256": digest(t.public),
        "sealed": t.sealed,
        "grade": t.grade,
        "transcript": trace,
        "events": t.env._log if t.carry else t.env.events,
    }
    if not t.carry:
        from .analysis import score_steps

        private["decisions"] = score_steps(
            {
                **t.grade,
                "events": t.env.events,
                "arm": cfg.arm,
                "domain": t.env.card["domain"],
            },
            t.env.card,
        )
    data = json.dumps(private, ensure_ascii=False, allow_nan=False, indent=2)
    with cfg.judge.open("x", encoding="utf-8") as f:
        f.write(data + "\n")
    return 0


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    parser.add_argument("--level", choices=LEVELS, default="L1")
    parser.add_argument("--arm", choices=ARMS, default="VMT")
    parser.add_argument("--split", choices=("dev", "transfer"), default="dev")
    parser.add_argument("--fault", choices=FAULTS, default="clean")
    parser.add_argument("--sign", type=int, choices=(-1, 1), default=1)
    parser.add_argument("--hide-force", action="store_true")
    parser.add_argument("--hide-pose", action="store_true")
    parser.add_argument("--judge", type=Path, required=True)
    cfg = parser.parse_args()
    if cfg.judge.exists() or not cfg.judge.parent.is_dir():
        parser.error("judge requires an unused filename in an existing directory")
    # Reserve the original stdout for JSONL. Discard SDK chatter, including the private verdict.
    with os.fdopen(os.dup(1), "w", encoding="utf-8") as wire:
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)

        def send(obj):
            print(
                json.dumps(obj, ensure_ascii=False, allow_nan=False),
                file=wire,
                flush=True,
            )

        return run(cfg, send)


if __name__ == "__main__":
    raise SystemExit(main())
