"""Fresh isolated Codex/RUA trials. One model per attempt, one simulator per worker."""

import argparse
import json
import random
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from live.match import write_json
from material_bench import driver as d
from material_bench.prepare import fingerprints
from materials_v2.spec import LEVELS, make, prompt
from materials_v2.v2_adapter import tools

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent / "output/benchmark/v2-astra-high"
MODEL = "gpt-6.3-astra"
EFFORT = "high"
assert d.MODEL == MODEL
d.EFFORT = EFFORT
if str(HERE) not in d.integrations.__path__:
    d.integrations.__path__.append(str(HERE))
FILES = [
    "run.py",
    "spec.py",
    "judge.py",
    "motion.py",
    "physics.py",
    "scene.py",
    "v2_adapter.py",
    "../concept_v2/design.py",
]


def read(f):
    return json.loads(f.read_text())


def initialize(root):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    private = root / "private.json"
    cases = make()
    if not private.exists():
        write_json(private, cases)
    assert read(private) == cases
    protocol = dict(
        model=MODEL,
        effort=EFFORT,
        levels=LEVELS,
        n=len(cases),
        max_attempts=3,
        call_cap=20,
        score="1/k after first pass, else 0. Average items per D, then 7 equal domains.",
        private_digest=d.digest(private),
        source={f: d.digest(HERE / f) for f in FILES},
        base=fingerprints(),
    )
    if not (root / "manifest.json").exists():
        write_json(root / "manifest.json", dict(frozen=d.now(), **protocol))
    snap = read(root / "manifest.json")
    del snap["frozen"]
    if snap != protocol:
        raise RuntimeError("Source or case mismatch. Use a new output directory.")
    return cases


class Episode(d.Trial):
    def __init__(self, folder, c, level, k, rig):
        self.case = dict(
            c,
            id=str(k),
            modes=[t for t in tools(c, level) if t not in ("observe", "submit")],
        )
        self.path = folder / str(k)
        self.path.mkdir(exist_ok=False)
        self.level = level
        self.rig = rig
        self.t0 = time.monotonic()
        self.started = d.now()
        self.steps = []
        self.events = []
        self.runtime = dict(level=level, case=c["source_id"])
        self.message = ""
        self.submission = self.fault = self.result = None
        self.bridge = SimpleNamespace(cancelled=threading.Event())
        self.left = c["budget"]
        self.prompt = prompt(c, level)
        self.config = dict(base=d.BASE, developer=d.GUIDE, prompt=self.prompt, tools=[])
        self.status = "setup"
        self.history = []
        self.prior = None
        self.save()

    def call(self, name, **args):
        if self.submission:
            return {"status": "closed"}
        if name in ("observe", "submit"):
            return super().call(name, **args)
        if name == "prior":
            if self.history or self.prior:
                return {"status": "invalid", "reason": "初判已封存或检测已开始"}
            self.prior = args
            return dict(
                status="prior_recorded",
                prediction=args["prediction"],
                look=args["look"],
                remaining=self.left,
            )
        if self.case["family"] == "D3" and self.prior is None:
            return {"status": "invalid", "reason": "必须先记录初判"}
        cost = int(args.get("read") != "state")
        if cost > self.left:
            return dict(status="over_budget", remaining=self.left)
        step = self.steps[-1]
        index = len(self.steps)
        data = self.robot(
            "motion",
            index=index,
            level=self.level,
            args={k: v for k, v in args.items() if k not in ("basis", "intent")},
        )
        if data["media"]:
            step.update(
                jpg=f"{index:02}.jpg",
                csv=f"{index:02}.csv",
                video=f"{index:02}.mp4",
                series=data["series"],
            )
            step["image_digest"] = d.digest(self.path / step["jpg"])
        obs = data["obs"]
        self.left -= cost
        step["cost"] = cost
        obs["remaining"] = self.left
        self.history.append(
            {k: v for k, v in obs.items() if k not in ("state", "relative_um")}
        )
        return obs


def execute(t):
    t.robot("setup", case=t.case)
    t.config.update(board="board.jpg", board_digest=d.digest(t.path / "board.jpg"))
    adapter = d.integrations.load_integration("v2_adapter")
    adapter.active_trial = t
    cfg = d.SessionConfig(
        integration="v2_adapter",
        instruction=t.prompt,
        output_dir=t.path / "uni",
        env_url="http://in-process.invalid",
        no_sam3=True,
        tool_return_mode="immediate",
        resource_scheduling="global-serial",
        telemetry="off",
    )
    with d.Session(cfg) as session:
        with tempfile.TemporaryDirectory(prefix="msv2-") as w:
            client = d.Client(t, w)
            try:
                client.start(session.tools)
                client.play()
            finally:
                client.close()
        result = session.finish()
        assert t.result and result.task_success == t.result["correct"]
    usage = t.runtime["tokens"]
    assert (
        t.runtime["model"] == MODEL
        and t.runtime["effort"] == EFFORT
        and usage["totalTokens"] == usage["inputTokens"] + usage["outputTokens"] > 0
    )
    t.status = "done"
    t.save()


def next_k(folder):
    for k in (1, 2, 3):
        p = folder / str(k)
        if not p.exists():
            return k
        t = read(p / "trace.json")
        if t["status"] == "error":
            return k
        if t["status"] != "done":
            raise RuntimeError(f"In progress: {p}")
        if t["grade"]["correct"]:
            return


def worker(root, pairs):
    cases = initialize(root)
    with subprocess.Popen(
        [sys.executable, "-m", "materials_v2.motion"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as rig:
        try:
            for code in pairs:
                level = code[:2]
                key = code[2:]
                folder = root / level / key
                folder.mkdir(exist_ok=True, parents=True)
                while (k := next_k(folder)) is not None:
                    if (folder / str(k)).exists():
                        f = root / "infrastructure" / code
                        f.mkdir(exist_ok=True, parents=True)
                        (folder / str(k)).rename(f / f"{k}-{time.time_ns()}")
                    t = Episode(folder, cases[key], level, k, rig)
                    try:
                        execute(t)
                    except BaseException as e:
                        t.record("infrastructure", reason=type(e).__name__)
                        t.status = "error"
                        t.save()
                        raise
                    print(
                        d.now(),
                        level,
                        key,
                        k,
                        t.result["reason"],
                        t.runtime["tokens"]["totalTokens"],
                        t.elapsed(),
                        flush=True,
                    )
        finally:
            rig.stdin.close()


def batch(root, n, only):
    cases = initialize(root)
    todo = [
        lvl + key
        for key in cases
        for lvl in LEVELS
        if (not only or lvl + key in only) and next_k(root / lvl / key)
    ]
    random.Random(3417).shuffle(todo)
    print("Pending:", len(todo), "workers:", n, flush=True)

    # Each task is isolated in an OS process. Allow faster workers to take the next bundle.
    def do(job):
        i, codes = job
        with (root / f"run-{i:03}.log").open("a") as out:
            p = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "materials_v2.run",
                    "--root",
                    str(root),
                    "--ids",
                    *codes,
                ],
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        print(i, codes, "exit", p.returncode, flush=True)
        return p.returncode

    jobs = list(enumerate([todo[i : i + 3] for i in range(0, len(todo), 3)]))
    with ThreadPoolExecutor(max_workers=n) as pool:
        codes = list(pool.map(do, jobs))
    if any(codes):
        raise RuntimeError("Some workers stopped. See logs.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=DEFAULT)
    p.add_argument("--workers", type=int, default=4, choices=range(1, 7))
    p.add_argument("--ids", nargs="+")
    p.add_argument("--only", nargs="+")
    a = p.parse_args()
    if a.ids:
        worker(a.root.resolve(), a.ids)
    else:
        batch(a.root.resolve(), a.workers, a.only)
