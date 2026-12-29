"""V4 single-episode JSONL host for a trusted launcher. No model provider."""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from uni_robot_agent import Session, SessionConfig, integrations

from materials_v3.bank import digest
from materials_v3.carry import digest as tempo_digest
from materials_v3.host import parse

OPEN_FIELDS = {
    "assembly": {"task", "tools", "budget", "order", "loads_N", "fixed", "image"},
    "match": {"task", "tools", "budget", "reference", "fixed"},
    "tempo": {"task", "tools", "feedback", "target_N", "cap_N", "observation"},
}
REPLY_FIELDS = {
    "assembly": {
        "status",
        "remaining",
        "site",
        "action",
        "pitch_mm",
        "force_N",
        "depth_mm",
    },
    "match": {"status", "remaining", "slot", "axis", "ratio"},
    "tempo": {
        "status",
        "done",
        "time_ms",
        "busy_ms",
        "offset_mm",
        "sample_ms",
        "fingers_N",
    },
}


class Trial:
    def __init__(self, cfg):
        self.tempo = cfg.task == "tempo"
        if not self.tempo and cfg.fault is not None:
            raise ValueError("fault only applies to tempo")
        if cfg.task == "assembly":
            from .assembly import Assembly

            self.env = Assembly(cfg.key, cfg.mode)
        elif cfg.task == "match":
            from .match import Match

            if cfg.mode not in ("A", "blank", "B"):
                raise ValueError("Unknown matching mode")
            self.env = Match(cfg.key, cfg.mode)
        else:
            from .tempo import TempoEnv

            self.env = TempoEnv(cfg.key, cfg.fault, cfg.mode)
        self.public = self.env.opening()
        self.tools = self.public["tools"]
        self.closed = self.sealed = False
        self.grade = self.success = None

    def step(self, name, args):
        receipt = self.env.step(name, args)
        self.closed = bool(receipt.get("done")) if self.tempo else self.env.done
        if self.closed and self.tempo:
            self.sealed = True
            return {"status": "sealed", "done": True, "time_ms": receipt["time_ms"]}
        self.sealed = receipt.get("status") == "sealed"
        return receipt

    def finalize(self):
        if not self.closed:
            raise RuntimeError("unsealed")
        self.grade = self.env.assess()
        self.success = bool(self.grade["success" if self.tempo else "quality"])


def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON field")
    return obj


def request(line, tools):
    try:
        json.loads(line, object_pairs_hook=unique)
    except (TypeError, ValueError, RecursionError, OverflowError):
        return None
    return parse(line, tools)


def verify_public(obj):
    if isinstance(obj, dict):
        private_keys = {
            "truth",
            "expected",
            "grade",
            "info",
            "fault",
            "success",
            "quality",
            "scores",
            "key",
            "why",
            "source_repeat",
            "candidate_repeat",
            "applied_mm",
            "reference_mm",
            "initial",
            "condition",
            "anon",
            "peak_N",
        }
        if private_keys.intersection(obj):
            raise RuntimeError("forbidden public field")
        for value in obj.values():
            verify_public(value)
    elif isinstance(obj, list):
        for value in obj:
            verify_public(value)


def run(cfg, wire):
    def send(obj, fields):
        if not isinstance(obj, dict) or set(obj) - fields:
            raise RuntimeError("unexpected public fields")
        verify_public(obj)
        print(
            json.dumps(obj, ensure_ascii=False, allow_nan=False), file=wire, flush=True
        )

    trial = Trial(cfg)
    package = str(Path(__file__).resolve().parent)
    if package not in integrations.__path__:
        integrations.__path__.append(package)
    adapter = integrations.load_integration("v4_adapter")
    transcript = []
    with tempfile.TemporaryDirectory(prefix="materials-v4-") as tmp:
        config = SessionConfig(
            integration="v4_adapter",
            instruction=trial.public["task"],
            output_dir=Path(tmp) / "uni",
            env_url="http://in-process.invalid",
            no_sam3=True,
            tool_return_mode="immediate",
            resource_scheduling="global-serial",
            telemetry="off",
        )
        adapter.active = trial
        try:
            with Session(config) as session:
                send(trial.public, OPEN_FIELDS[cfg.task])
                while not trial.closed:
                    line = sys.stdin.buffer.readline(65537)
                    if not line or len(line) > 65536:
                        return 2
                    req = request(line, trial.tools)
                    if req is None:
                        obs = trial.step("", {})
                    else:
                        result = session.tools.call(
                            req["tool"], req["args"], timeout=100
                        )
                        if not result.success or not isinstance(result.obs, dict):
                            raise RuntimeError("SDK failure")
                        obs = result.obs
                    transcript.append({"request": req, "reply": obs})
                    send(obs, REPLY_FIELDS[cfg.task])
                outcome = session.finish()
                if not outcome.accepted or outcome.task_success != trial.success:
                    raise RuntimeError("inconsistent SDK result")
        finally:
            adapter.active = None
    private = {
        "config": {k: v for k, v in vars(cfg).items() if k != "judge"},
        "protocol": (tempo_digest if trial.tempo else digest)(trial.public),
        "sealed": trial.sealed,
        "grade": {k: v for k, v in trial.grade.items() if k != "events"},
        "transcript": transcript,
        "events": trial.env._steps if trial.tempo else trial.env.events,
    }
    text = json.dumps(private, ensure_ascii=False, allow_nan=False, indent=2)
    with cfg.judge.open("x", encoding="utf-8") as fp:
        fp.write(text + "\n")
    return 0


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=("assembly", "match", "tempo"), required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--mode")
    parser.add_argument("--fault")
    parser.add_argument("--judge", type=Path, required=True)
    cfg = parser.parse_args()
    if cfg.mode is None:
        cfg.mode = "stream0" if cfg.task == "tempo" else "B"
    if cfg.task == "tempo" and cfg.fault is None:
        cfg.fault = "early_return"
    if cfg.judge.exists() or not cfg.judge.parent.is_dir():
        parser.error("judge must be an unused file in an existing directory")
    # Reserve original stdout for the public protocol. SDK logs include private outcomes.
    with os.fdopen(os.dup(1), "w", encoding="utf-8") as wire:
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
        return run(cfg, wire)


if __name__ == "__main__":
    raise SystemExit(main())
