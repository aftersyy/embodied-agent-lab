"""Parallelize independent sessions; resume only trials that were never started."""

import argparse
import json
import random
import subprocess
import sys
import time
from pathlib import Path

from material_bench.prepare import calibrate, freeze


def batch(root, n, seed):
    if not root.exists():
        calibrate(root, seed)
        freeze(root)
    if not (root / "manifest.json").is_file():
        raise ValueError("Incomplete calibration; choose a fresh directory")
    raw = json.loads((root / "private.json").read_text())
    if raw["seed"] != seed:
        raise ValueError("Seed changed")
    pending = [name for name in raw["trials"] if not (root / name).exists()]
    random.Random(seed).shuffle(pending)
    procs = []
    try:
        for i in range(n):
            jobs = pending[i::n]
            if not jobs:
                break
            with (root / f"worker-{i}.log").open("a") as out:
                print(f"worker {i}", jobs, flush=True)
                procs.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "material_bench.driver",
                            str(root),
                            *jobs,
                        ],
                        stdout=out,
                        stderr=subprocess.STDOUT,
                    )
                )
            time.sleep(0.4)
        codes = [p.wait() for p in procs]
        if any(codes):
            raise RuntimeError(f"Inspect worker logs: {codes}")
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
                p.wait()
    problems = []
    for name in raw["trials"]:
        f = root / name / "trace.json"
        if not f.exists() or json.loads(f.read_text())["status"] != "done":
            problems.append(name)
    if problems:
        raise RuntimeError(f"Unfinished trials (preserved): {problems}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, choices=[1, 2, 3], default=1)
    ap.add_argument("--seed", type=int, default=61427)
    a = ap.parse_args()
    batch(a.root.resolve(), a.workers, a.seed)
