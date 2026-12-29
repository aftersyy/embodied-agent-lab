"""Independent Astra High episodes on matched tasks. One OS worker per simulator."""

import argparse
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

from live.match import write_json
from material_bench import driver as d
from material_bench.prepare import fingerprints
from material_bench.spec import PRIMARY

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent / "output/benchmark/astra-high"
MODEL = "gpt-6.3-astra"
EFFORT = "high"
TRIALS = 3
assert d.MODEL == MODEL
# App-server request, model availability check and runtime log all use the same value.
d.EFFORT = EFFORT
if str(HERE) not in d.integrations.__path__:
    d.integrations.__path__.append(str(HERE))


def passed(trace):
    grade = trace["grade"]
    return bool(
        grade["correct"]
        and not grade["missing"]
        and not grade["invalid"]
        and not grade.get("unsafe")
    )


def filemap(level):
    names = ["run.py"]
    if level != "L1":
        names += ["layer_adapter.py", "policy.py", "motion.py", level.lower() + ".py"]
    return {
        **{"baseline/" + k: v for k, v in fingerprints().items()},
        **{n: d.digest(HERE / n) for n in names},
    }


def initialize(root, level):
    root.mkdir(exist_ok=True, parents=True, mode=0o700)
    base = HERE.parent / "output/benchmark/v1-astra"
    private = root / "private.json"
    if not private.exists():
        manifest = json.loads((base / "manifest.json").read_text())
        assert d.digest(base / "private.json") == manifest["case_digest"]
        assert fingerprints() == manifest["files"]
        data = json.loads((base / "private.json").read_text())
        data["trials"] = {
            k: v for k, v in data["trials"].items() if v["case"]["family"] in PRIMARY
        }
        assert len(data["trials"]) == 21
        write_json(private, data)
    folder = root / level
    folder.mkdir(exist_ok=True)
    sealed = folder / "manifest.json"
    details = dict(
        cases=d.digest(private),
        source=filemap(level),
        model=MODEL,
        effort=EFFORT,
        level=level,
        max_attempts=TRIALS,
        score="1/k for first complete and correct attempt k, zero after three failures. Fresh thread, same case. Invalid calls disqualify.",
    )
    if not sealed.exists():
        with sealed.open("x") as f:
            json.dump(dict(frozen=d.now(), **details), f, indent=2)
    frozen = json.loads(sealed.read_text())
    del frozen["frozen"]
    if frozen != details:
        raise ValueError("Frozen protocol changed; start a new run directory")
    return json.loads(private.read_text())["trials"]


def custom_execute(t):
    t.robot("setup", case=t.case)
    t.config.update(board="board.jpg", board_digest=d.digest(t.path / "board.jpg"))
    adapter = d.integrations.load_integration("layer_adapter")
    adapter.active_trial = t
    cfg = d.SessionConfig(
        integration="layer_adapter",
        instruction=t.prompt,
        output_dir=t.path / "uni",
        env_url="http://in-process.invalid",
        no_sam3=True,
        tool_return_mode="immediate",
        resource_scheduling="global-serial",
        telemetry="off",
    )
    with d.Session(cfg) as session:
        with tempfile.TemporaryDirectory(prefix="ms-high-") as work:
            client = d.Client(t, work)
            try:
                client.start(session.tools)
                client.play()
            finally:
                client.close()
        result = session.finish()
        assert t.result is not None and t.result["correct"] == result.task_success
    t.status = "done"
    t.save()


def next_attempt(folder):
    for k in range(1, TRIALS + 1):
        f = folder / str(k) / "trace.json"
        if not f.parent.exists():
            return k
        if not f.exists():
            raise ValueError(f"Partial directory: {f.parent}")
        hist = json.loads(f.read_text())
        if hist["status"] != "done" or "tokens" not in hist["runtime"]:
            raise ValueError(f"Incomplete: {f}")
        if passed(hist):
            break
    return None


def worker(root, level, ids):
    pairs = initialize(root, level)
    exe = ["material_bench.rig"] if level == "L1" else ["levels.motion", level]
    trial, execute = d.Trial, d.execute
    if level != "L1":
        from levels.policy import configure

        trial = configure(level)
        execute = custom_execute
    with subprocess.Popen(
        [sys.executable, "-m", *exe],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as rig:
        try:
            for key in ids:
                folder = root / level / key
                folder.mkdir(exist_ok=True)
                while (k := next_attempt(folder)) is not None:
                    # Network or SDK failure is retained, never converted to a scored attempt.
                    record = json.loads(json.dumps(pairs[key]))
                    record["case"].update(id=str(k), source_id=key, level=level)
                    t = trial(folder, record, rig)
                    try:
                        execute(t)
                        trace = json.loads((t.path / "trace.json").read_text())
                        assert (
                            trace["runtime"]["model"] == MODEL
                            and trace["runtime"]["effort"] == EFFORT
                        )
                        tok = trace["runtime"]["tokens"]
                        assert (
                            tok["totalTokens"] > 0
                            and tok["totalTokens"]
                            == tok["inputTokens"] + tok["outputTokens"]
                        )
                        print(
                            key,
                            k,
                            passed(trace),
                            tok["totalTokens"],
                            trace["duration"],
                            flush=True,
                        )
                    except BaseException as e:
                        t.record("infrastructure", reason=type(e).__name__)
                        t.status = "error"
                        t.save()
                        raise
        finally:
            rig.stdin.close()


def batch(root, level, n):
    cases = initialize(root, level)
    todo = [key for key in cases if next_attempt(root / level / key) is not None]
    random.Random(628).shuffle(todo)
    procs = []
    for i in range(n):
        ids = todo[i::n]
        if not ids:
            break
        with (root / level / f"worker-{i}.log").open("a") as out:
            print(level, i, ids, flush=True)
            procs.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "levels.run",
                        level,
                        "--out",
                        str(root),
                        "--ids",
                        *ids,
                    ],
                    stdout=out,
                    stderr=subprocess.STDOUT,
                )
            )
    codes = [p.wait() for p in procs]
    if any(codes):
        raise RuntimeError(f"See logs {level} {codes}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("level", choices=["L1", "L2", "L3"])
    ap.add_argument("--workers", type=int, choices=[1, 2, 3, 4], default=3)
    ap.add_argument("--out", type=Path, default=DEFAULT)
    ap.add_argument("--ids", nargs="+")
    a = ap.parse_args()
    if a.ids:
        worker(a.out.resolve(), a.level, a.ids)
    else:
        batch(a.out.resolve(), a.level, a.workers)
