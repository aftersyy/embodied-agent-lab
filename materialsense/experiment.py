"""Python and command line interface for local experiments and sensor checks."""

import argparse
import csv
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from bench import FINGERS, SAMPLES, Action, Workbench, report
from build_scene import HERE, STANDARDS


def save(rows, result, path=None):
    if path is None:
        name = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = (
            HERE
            / "output"
            / "runs"
            / f"{name}-{result['sample']}-{result['finger']}-{result['mode']}"
        )
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    with (path / "sensors.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(vars(rows[0]))
        writer.writerows(
            [f"{v:.7f}" if isinstance(v, float) else v for v in vars(row).values()]
            for row in rows
        )
    (path / "summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    return path


def check(trial, rows):
    # Calibration only. No label or measurement target is provided to the controller.
    k, mu = STANDARDS[list(SAMPLES).index(trial["sample"])]
    target = trial["force"]
    channels = [
        getattr(r, n + "_N") for r in rows for n in FINGERS if n != trial["finger"]
    ]
    tests = {
        "stable press": abs(trial["press_N"] - target) < 0.05,
        "fixture travel": abs(trial["compression_mm"] - 1000 * target / k) < 0.105,
        "contact sustained": trial["min_reading_N"] > 0.8 * target,
        "peak": trial["max_N"] < 1.32 * target,
        "release": trial["final_N"] < 0.001 and abs(rows[-1].travel_mm) < 0.01,
        "no other contacts": trial["other_contacts"] == 0,
        "channel isolation": max(channels) < 0.001,
        "finite": all(np.isfinite(v) for v in trial.values() if isinstance(v, float)),
    }
    if trial["mode"] == "slide":
        tests.update(
            {
                "slide ratio": trial["ratio"] is not None
                and abs(trial["ratio"] - mu) < 0.03,
                "actual displacement": trial["slide_mm"] > 4,
            }
        )
    return [key for key, ok in tests.items() if not ok]


def verify(b, full):
    records = []
    start = time.perf_counter()
    for force in [2.0, 1.0, 1.5] if full else [2.0]:
        for mode in ["slide", "press"] if full else ["slide"]:
            for finger in FINGERS:
                for s in SAMPLES:
                    a = Action(s, finger, mode, force)
                    rows = list(b.run(a))
                    w = report(a, rows)
                    errors = check(w, rows)
                    w["check"] = " / ".join(errors) if errors else "PASS"
                    records.append(w)
                    if errors:
                        print("FAIL", a, errors, flush=True)
                    if (
                        force == 2
                        and mode == "slide"
                        and s == "B"
                        and finger == "index"
                    ):
                        save(rows, w, HERE / "output" / "example")
                print(f"{len(records)} runs / {finger}, {mode}, {force} N", flush=True)
    duration = time.perf_counter() - start
    dest = HERE / "output" / ("validation-full.csv" if full else "validation.csv")
    dest.parent.mkdir(exist_ok=True)
    with dest.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    passed = sum(w["check"] == "PASS" for w in records)
    print(f"{passed}/{len(records)} passed in {duration:.2f} s.  {dest}")
    return passed == len(records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sample", default="B", choices=SAMPLES)
    p.add_argument("--finger", default="index", choices=FINGERS)
    p.add_argument("--mode", default="slide", choices=["slide", "press"])
    p.add_argument("--force", default=2.0, type=float, choices=[1.0, 1.5, 2.0])
    p.add_argument("--verify", choices=["quick", "full"])
    args = p.parse_args()
    bench = Workbench()
    if args.verify:
        raise SystemExit(0 if verify(bench, args.verify == "full") else 1)
    action = Action(args.sample, args.finger, args.mode, args.force)
    rows = list(bench.run(action))
    results = report(action, rows)
    print(json.dumps({**results, "directory": str(save(rows, results))}, indent=2))
