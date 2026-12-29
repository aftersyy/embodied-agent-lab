"""Isolated pilot workers with file locks and write-once, metered results."""

import fcntl
import json
import os
import shutil
import sys
import threading
import time
import traceback
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

from kimi_trial.client import provider, relay
from kimi_trial.isolation import Failure, check
from kimi_trial.run import isolated_directory
from materials_v2.run import d
from materials_v4 import host
from trio.plan import HOSTS, MODELS

from . import protocol as proto
from .client import Local, Remote
from .gate import Gate, ReplayGate
from .resilient import metered


def restrict(fam):
    top = proto.OUTPUT.parent.resolve()
    own = (proto.OUTPUT / fam).resolve()
    allowed = {
        (proto.V4 / x).resolve()
        for x in [
            "plan/pilot.csv",
            "assembly/board.jpg",
            "assembly/observations.json",
            "leather/records.json",
        ]
    }

    def guard(event, args):
        if event == "open" and isinstance(args[0], (str, bytes)):
            path = Path(os.fsdecode(args[0])).resolve()
            if (
                path.is_relative_to(top)
                and not path.is_relative_to(own)
                and path not in allowed
            ):
                raise Failure("禁止读取历史结果")

    sys.addaudithook(guard)


class Episode:
    def __init__(self, path, row, fam):
        self.path = path
        self.row = row
        self.family = fam
        self.engine = MODELS[fam]
        self.gate_type = ReplayGate if fam == "deepseek" else Gate
        self.cfg, self.env = proto.make(row)
        self.prompt = proto.prompt(self.env.public)
        self.steps = []
        self.metrics = []
        self.issue = None
        self.submission = False
        self.runtime = {}
        self.bridge = SimpleNamespace(cancelled=threading.Event())
        board = None
        if "image" in self.env.public:
            photo = path / "board.jpg"
            shutil.copyfile(proto.V4 / "assembly/board.jpg", photo)
            board = d.digest(photo)
        self.config = {
            "base": proto.BASE,
            "developer": proto.GUIDE,
            "prompt": self.prompt,
            "board_digest": board,
        }

    def record(self, kind, **fields):
        with (self.path / "log.jsonl").open("a") as f:
            f.write(d.compact(dict(kind=kind, **fields)) + "\n")

    def result(self, end):
        t = self
        thread = t.runtime["thread_sha256"]
        steps = []
        transcript = []
        last = 0
        for i, s in enumerate(t.steps):
            inp = (
                {"prompt": t.prompt, "image": "image" in t.env.public}
                if i == 0
                else t.steps[i - 1]["reply"]
            )
            now = s["end"] if i < len(t.steps) - 1 else end
            steps.append(
                {
                    "input": inp,
                    "output": {"tool": s["tool"], "args": s["args"]},
                    "cost": {"seconds": round(now - last, 5)},
                    "call_id": s["id"],
                }
            )
            transcript.append({"request": s["request"], "reply": s["reply"]})
            last = now
        grade = {k: v for k, v in t.env.grade.items() if k != "events"}
        cost = {
            k: sum(x[v] for x in t.metrics)
            for k, v in [
                ("tokens", "total"),
                ("input_tokens", "input"),
                ("output_tokens", "output"),
                ("cached_tokens", "cached"),
            ]
        }
        cost["seconds"] = round(end, 5)
        if self.family != "astra":
            checks = [
                json.loads(x)
                for x in (t.path / "context-checks.jsonl").read_text().splitlines()
            ]
            check(
                len(checks) == len(t.metrics)
                and all(
                    a["accepted"]
                    and a["thread_sha256"] == thread
                    and a["model"] == t.engine[0]
                    and a["effort"] == t.engine[1]
                    for a in checks
                ),
                "单局回执链不全",
            )
        else:
            checks = []
        return {
            "config": t.cfg,
            "protocol": t.row["protocol"],
            "sealed": t.env.sealed,
            "grade": grade,
            "transcript": transcript,
            "events": t.env.env.events,
            "family": t.family,
            "slot": t.row["slot"],
            "opening": t.env.public,
            "steps": steps,
            "cost": cost,
            "thread": thread,
            "instructions": t.config,
            "started": t.started,
            "runtime": t.runtime,
            "usage": t.metrics,
            "checks": checks,
        }


def play(t, send):
    path = str(proto.ROOT / "materials_v4")
    if path not in host.integrations.__path__:
        host.integrations.__path__.append(path)
    adapter = host.integrations.load_integration("v4_adapter")
    adapter.active = t.env
    t.started = d.now()
    t.begin = time.monotonic()
    try:
        with isolated_directory() as w:
            cfg = host.SessionConfig(
                integration="v4_adapter",
                instruction=t.env.public["task"],
                output_dir=Path(w) / "uni",
                env_url="http://in-process.invalid",
                no_sam3=True,
                tool_return_mode="immediate",
                resource_scheduling="global-serial",
                telemetry="off",
            )
            with (
                host.Session(cfg) as session,
                relay(t, send) if send else nullcontext(None) as auth,
            ):
                if send:
                    c = Remote(t, w, *auth)
                else:
                    empty = Path(w) / "empty"
                    empty.mkdir(mode=0o700)
                    c = Local(t, empty)
                try:
                    c.start(session.tools)
                    c.play()
                    if not t.env.closed:
                        t.record("incomplete", actions=len(t.steps))
                        t.env.closed = t.env.env.done = True
                    outcome = session.finish()
                    check(
                        outcome.accepted and outcome.task_success == t.env.success,
                        "封卷结果不一致",
                    )
                    end = time.monotonic() - t.begin
                    result = t.result(end)
                    (t.path / "result.tmp").write_text(d.compact(result))
                finally:
                    c.close()
    finally:
        adapter.active = None


def main():
    os.umask(0o077)
    family, site = sys.argv[1:]
    assert family in MODELS
    restrict(family)
    send = None
    if family != "astra":
        assert site in HOSTS and (family == "deepseek") == (site == "ds")
        send = metered(provider(HOSTS[site], sys.stdin.readline().strip()))
        sys.stdin.close()
    root = proto.OUTPUT / family
    tasks = root / "tasks"
    runs = root / "runs"
    for p in [tasks, runs, root / "sessions"]:
        p.mkdir(exist_ok=True, parents=True)
    rows = proto.jobs()
    for row in rows:
        if (root / "STOP").exists() or (root / "PAUSE").exists():
            break
        slot = row["slot"]
        final = runs / (slot + ".json")
        if final.exists():
            continue
        with (tasks / slot).open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            if final.exists():
                continue
            path = root / "sessions" / slot
            if path.exists():
                print("HOLD", slot, "inspect earlier unclosed request", flush=True)
                continue
            path.mkdir()
            t = Episode(path, row, family)
            print("START", d.now(), slot, row["task"], row["mode"], flush=True)
            try:
                play(t, send)
            except Exception as exc:
                print(
                    "HELD",
                    slot,
                    t.issue
                    or (str(exc) if isinstance(exc, Failure) else type(exc).__name__),
                    len(t.steps),
                    len(t.metrics),
                    flush=True,
                )
                raise
            (path / "result.tmp").rename(final)
            print(
                "DONE",
                d.now(),
                slot,
                len(t.steps),
                sum(x["total"] for x in t.metrics),
                flush=True,
            )
    if len(list(runs.glob("*.json"))) == 156:
        (root / "COMPLETE").touch()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 -- log only sanitized frame locations
        print(
            "STOP",
            type(exc).__name__,
            [
                (Path(f.filename).name, f.lineno)
                for f in traceback.extract_tb(exc.__traceback__)
            ][-8:],
            flush=True,
        )
        sys.exit(1)
