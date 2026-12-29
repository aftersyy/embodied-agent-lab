"""One provider per OS process. Never opens the other candidates' results."""

import fcntl
import json
import os
import random
import sys
import time
from pathlib import Path

from kimi_trial.client import Failure, provider
from kimi_trial.neutral import digest
from kimi_trial.run import execute, simulator, trial
from materials_v2 import run

from .plan import HOSTS, MODELS, OUTPUT, PINS, TASKS, plan


def lock_reader(family):
    # Prevent accidental dependencies on other archives in the Python execution harness.
    benchmark = OUTPUT.parent.resolve()
    own = (OUTPUT / family).resolve()
    plan_path = (OUTPUT / "plan.json").resolve()

    def guard(event, args):
        if event == "open" and isinstance(args[0], (bytes, str)):
            file = Path(os.fsdecode(args[0])).resolve()
            if (
                file.is_relative_to(benchmark)
                and not file.is_relative_to(own)
                and file != plan_path
            ):
                raise Failure("访问外部历史记录被拦截")

    sys.addaudithook(guard)


def run_one(root, level, case, family, send):
    path = root / "raw" / level / case
    path.mkdir(exist_ok=True, parents=True)
    for k in range(1, 4):
        p = path / str(k)
        if p.exists():
            if (p / "trace.json").exists():
                tr = run.read(p / "trace.json")
                if tr["status"] == "done":
                    assert tr["runtime"]["model"] == MODELS[family][0]
                    if tr["grade"]["correct"]:
                        return
                    continue
            stash = root / "infrastructure" / level / case
            stash.mkdir(parents=True, exist_ok=True)
            p.rename(stash / (str(k) + "-" + str(time.time_ns())))
        with simulator() as rig:
            t = trial(root / "raw", level, case, k, rig)
            t.engine = MODELS[family]
            t.protocol_path = PINS
            print("START", run.d.now(), level, case, k, flush=True)
            try:
                execute(t, send)
            except BaseException as exc:
                why = getattr(t, "issue", None) or (
                    str(exc) if isinstance(exc, Failure) else type(exc).__name__
                )
                t.record("infrastructure", reason=why)
                t.status = "error"
                t.save()
                print(
                    "HOLD",
                    level,
                    case,
                    k,
                    why,
                    "calls",
                    len(t.steps),
                    "requests",
                    len(getattr(t, "metrics", [])),
                    flush=True,
                )
                raise
        receipts = [
            json.loads(line)
            for line in (p / "context-checks.jsonl").read_text().splitlines()
        ]
        assert len(receipts) == len(t.metrics)
        assert all(
            r["accepted"]
            and r["model"] == t.engine[0]
            and r["effort"] == t.engine[1]
            and r["thread_sha256"] == t.runtime["thread_sha256"]
            for r in receipts
        )
        print(
            "DONE",
            run.d.now(),
            level,
            case,
            k,
            t.result["correct"],
            len(t.steps),
            t.runtime["tokens"]["totalTokens"],
            t.elapsed(),
            flush=True,
        )
        if t.result["correct"]:
            return


def main():
    os.umask(0o077)
    family, site = sys.argv[1:]
    assert (
        family in {"kimi", "deepseek"}
        and site in HOSTS
        and (family == "deepseek") == (site == "ds")
    )
    lock_reader(family)
    assert digest(run.read(OUTPUT / "plan.json")) == digest(plan())
    root = OUTPUT / family
    send = provider(HOSTS[site], sys.stdin.readline().strip())
    sys.stdin.close()
    jobs = list(TASKS)
    random.Random(3417).shuffle(jobs)
    first = ("L1", "D1-01")
    jobs.remove(first)
    jobs.insert(0, first)
    tasks = root / "tasks"
    tasks.mkdir(exist_ok=True)
    for level, case in jobs:
        if (root / "STOP").exists() or (root / "PAUSE").exists():
            break
        tag = f"{level}-{case}"
        done = tasks / (tag + ".ok")
        if done.exists():
            continue
        with (tasks / tag).open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            if done.exists():
                continue
            run_one(root, level, case, family, send)
            done.touch()
    if len(list(tasks.glob("*.ok"))) == len(TASKS):
        (root / "COMPLETE").touch()
        print("COMPLETE", family, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 -- do not surface raw transport errors
        import traceback

        print(
            "STOP",
            type(exc).__name__,
            [
                (Path(f.filename).name, f.lineno)
                for f in traceback.extract_tb(exc.__traceback__)
            ][-7:],
            flush=True,
        )
        sys.exit(1)
