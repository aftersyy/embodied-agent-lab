"""Offline LeatherLib-style force/motion replay. Only the importer needs NumPy/h5py."""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

OUT = Path(__file__).resolve().parents[1] / "output/benchmark/v4/leather"
SCI = Path("local_inputs")
CODES = [f"S{i:02}" for i in range(1, 9)] + [
    "T01",
    "T02",
    "P01",
    "P02",
    "L1",
    "L2",
    "L3",
]
OBS = ("normal_N", "drag_N", "ratio", "depth_mm", "torsion_Nmm", "actual_speed_mm_s")


def condition(code):
    i = CODES.index(code)
    load = 1 if i >= 12 else 0.5 if i in (0, 1, 4, 5, 8, 10) else 4.0
    return {
        "condition": code,
        "load_N": load,
        "axis": "X" if i < 4 else "Y" if i < 8 else None,
        "speed_mm_s": (2, 4)[i % 2] if i < 8 else None,
    }


def inventory(folder, archive):
    ins = {}
    if archive:
        with zipfile.ZipFile(archive) as z:

            def read(k):
                return list(csv.DictReader(io.StringIO(z.read(k).decode("utf-8-sig"))))

            trials = read("trials.csv")
            specimens = read("specimens.csv")
            conditions = json.loads(z.read("conditions.json"))
            keys = {
                (r["specimen_id"], r["condition_code"], int(r["repeat_index"]))
                for r in trials
            }
            if len(keys) != len(trials) or set(conditions) != set(CODES):
                raise ValueError("catalog key mismatch")
            ins = {
                "specimens": len(specimens),
                "conditions": len(conditions),
                "trials": len(trials),
                "h5_in_archive": sum(x.endswith(".h5") for x in z.namelist()),
            }
    roots = [
        d
        for root in ("采集到的数据", "Daimeng")
        for d in sorted((folder / root).glob("*/*"))
        if d.name in ("触觉", "C") and d.is_dir()
    ]
    if not roots or len(roots) > 26:
        raise ValueError("expected 1–26 local specimen folders")
    jobs = {}
    for i, root in enumerate(roots):
        for path in sorted(root.glob("*/*/*.h5")):
            desc = path.parents[1].name
            n = desc.split("-")[0]
            if n not in {"L1", "L2", "L3"} and n not in {str(j) for j in range(1, 13)}:
                raise ValueError("unrecognized protocol")
            code = n if n.startswith("L") else CODES[int(n) - 1]
            meta = condition(code)
            force = str(meta["load_N"]).removesuffix(".0").replace(".", "p")
            if f"_F{force}N" not in desc:
                raise ValueError("load mismatch")
            if code.startswith("S") and (
                f"_{meta['axis']}_" not in desc
                or f"_V{meta['speed_mm_s']}mmps" not in desc
            ):
                raise ValueError("sliding protocol mismatch")
            key = (chr(65 + i), code, int(path.parent.name))
            if key in jobs or key[-1] not in (1, 2, 3):
                raise ValueError("bad or duplicate repeat")
            jobs[key] = path
    return ins, jobs


def unwrap(a):
    import numpy as np

    a = np.asarray(a, dtype="i8")
    if len(a) < 2:
        raise ValueError("empty_stream")
    return a + np.cumsum(np.diff(a, prepend=a[0]) < -(2**31)) * (2**32)


def load(path):
    """Raw logger and standard release layouts share world coordinates and MCU time."""
    import h5py
    import numpy as np

    with h5py.File(path, "r") as f:
        done = f.attrs.get("recording_complete")
        if done is not None and not done:
            raise ValueError("incomplete")
        if "force_sensor/fast" in f:
            group = f["force_sensor/fast"]
            tf = unwrap(group["mcu_time_us"][:])
            world = group["world"][:]
            g = f["state"]
            raw = g["mcu_time_us"][:]
            keep = raw != 0
            ts = unwrap(raw[keep])
            ts += round((int(tf[0]) - int(ts[0])) / (2**32)) * (2**32)
            pose = np.column_stack(
                [g[f"sensor_{k}"][:][keep] for k in ("x_mm", "y_mm", "z_mm", "yaw_deg")]
            )
        else:
            tf = f["force/time_us"][:].astype("i8")
            world = f["force/world"][:]
            ts = f["motion/time_us"][:].astype("i8")
            pose = f["motion/pose"][:, :4]
            for prefix in ("force", "motion"):
                if (
                    f"{prefix}/segment_id" in f
                    and len(np.unique(f[f"{prefix}/segment_id"][:])) != 1
                ):
                    raise ValueError("multiple_clock_segments")
            for flag in ("time_valid", "pose_valid"):
                if f"motion/{flag}" in f and not f[f"motion/{flag}"][:].all():
                    raise ValueError("invalid_motion")
    if (
        world.shape != (len(tf), 6)
        or pose.shape != (len(ts), 4)
        or not np.isfinite(world).all()
        or not np.isfinite(pose).all()
    ):
        raise ValueError("invalid_shape_or_value")
    changed = np.r_[True, np.diff(ts) != 0]
    ts, pose = ts[changed], pose[changed]
    for t, limit in ((tf, 5000), (ts, 150000)):
        if len(t) < 20 or np.min(np.diff(t)) <= 0 or np.max(np.diff(t)) > limit:
            raise ValueError("timing_gap")
    return (
        (tf - tf[0]) / 1e6,
        world,
        (ts - tf[0]) / 1e6,
        pose,
        None if done is None else bool(done),
    )


def reduce_record(path, meta, audit):
    import numpy as np

    tf, world, ts, pose, done = load(path)
    audit.update(complete_flag=done, force_rows=len(tf), pose_updates=len(ts))
    z = pose[:, 2]
    # One particular experimental fixture. Below approach plane for >=1 s.
    if abs(z[0] + 98.67) > 1:
        raise ValueError("unsupported_fixture")
    plane = z[0] - 34
    starts, ends = (
        np.flatnonzero(np.diff(np.r_[0, (z < plane - 0.65).astype(int), 0]))
        .reshape(-1, 2)
        .T
    )
    spans = [(a, b) for a, b in zip(starts, ends) if ts[b - 1] - ts[a] >= 1]
    audit["contacts"] = len(spans)
    kind = meta["condition"][0]
    if len(spans) != {"S": 2, "T": 3, "P": 3, "L": 1}[kind]:
        raise ValueError("contact_count")
    if kind == "L":
        raise ValueError("sequence_not_segmented")
    normal = []
    drag = []
    depth = []
    speed = []
    signs = []
    torque = []

    def sample(lo, hi):
        if lo < tf[0] or hi > tf[-1] or hi - lo < 0.12:
            raise ValueError("unsupported_window")
        return np.median(
            world[np.searchsorted(tf, lo) : np.searchsorted(tf, hi)], axis=0
        )

    for a, b in spans:
        t = ts[a:b]
        # Small in-air offset measured just before the engagement.
        base = sample(t[0] - 0.7, t[0] - 0.35)
        if kind == "S":
            j = "XY".index(meta["axis"])
            x = pose[a:b, j]
            if not 37 <= abs(x[-1] - x[0]) <= 43:
                raise ValueError("travel")
            signs.append(int(np.sign(x[-1] - x[0])))
            u = (x - x[0]) / (x[-1] - x[0])
            keep = np.flatnonzero((u >= 0.2) & (u <= 0.8))
            if len(keep) < 5:
                raise ValueError("short_stroke")
            left, right = keep[0], keep[-1]
            speed.append(abs(x[right] - x[left]) / (t[right] - t[left]))
            y = sample(t[left], t[right])
            drag.append(y[j])
        elif kind == "P":
            lo, hi = t[-1] - 1.6, t[-1] - 0.6
            if lo < t[0] + 1:
                raise ValueError("short_hold")
            y = sample(lo, hi)
            depth.append(plane - np.median(z[a:b][(t >= lo) & (t <= hi)]))
        else:
            yaw = pose[a:b, 3]
            k = np.argmax(np.abs(yaw - yaw[0]))
            if k < 2 or k >= len(t) - 2 or abs(yaw[k] - yaw[0]) < 35:
                raise ValueError("rotation")
            fwd = sample(t[0] + 0.5 * (t[k] - t[0]), t[0] + 0.8 * (t[k] - t[0]))
            rev = sample(t[k] + 0.2 * (t[-1] - t[k]), t[k] + 0.6 * (t[-1] - t[k]))
            torque.append(abs(fwd[5] - rev[5]) * 500)
            y = (fwd + rev) / 2
        normal.append(base[2] - y[2])
    if min(normal) < 0.15:
        raise ValueError("contact_low")
    result = {"normal_N": median(normal)}
    if kind == "S":
        if sum(signs) != 0:
            raise ValueError("stroke_direction")
        d = abs(drag[1] - drag[0]) / 2
        result.update(
            drag_N=d, ratio=d / result["normal_N"], actual_speed_mm_s=median(speed)
        )
    elif kind == "P":
        result.update(depth_mm=median(depth))
    else:
        result.update(torsion_Nmm=median(torque))
    if not all(math.isfinite(v) for v in result.values()):
        raise ValueError("nonfinite")
    return {k: round(float(v), 5) for k, v in result.items()}


def ingest(jobs):
    rows = []
    audits = []
    for (sample, c, r), path in sorted(jobs.items()):
        row = {"sample": sample, "repeat": r, **condition(c)}
        audit = {"sample": sample, "repeat": r, "condition": c, "reason": None}
        row.update(dict.fromkeys(OBS))
        try:
            row.update(reduce_record(path, row, audit))
            row["valid"] = True
        except (OSError, KeyError, ValueError, IndexError) as exc:
            reason = str(exc)
            audit["reason"] = (
                reason
                if reason.replace("_", "").isalpha() and len(reason) < 35
                else "source_error"
            )
            row["valid"] = False
        rows.append(row)
        audits.append(audit)
    return rows, audits


def read_records(path=OUT / "records.json"):
    """Evaluator-side private records. Do not give the model filesystem access."""
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    seen = set()
    for row in rows:
        key = row["sample"], row["condition"], row["repeat"]
        if key in seen or type(key[-1]) is not int or key[-1] not in (1, 2, 3):
            raise ValueError("duplicate_or_invalid_repeat")
        seen.add(key)
        expected = condition(row["condition"])
        if (
            any(row[k] != v for k, v in expected.items())
            or type(row["valid"]) is not bool
        ):
            raise ValueError("metadata_mismatch")
        for k in OBS:
            v = row[k]
            if v is not None and (
                type(v) not in (float, int) or not math.isfinite(v) or not row["valid"]
            ):
                raise ValueError("bad_observation")
        if row["valid"]:
            required = {
                "S": ("drag_N", "ratio", "actual_speed_mm_s"),
                "P": ("depth_mm",),
                "T": ("torsion_Nmm",),
            }.get(key[1][0])
            if (
                not required
                or row["normal_N"] is None
                or row["normal_N"] <= 0
                or any(row[k] is None for k in required)
            ):
                raise ValueError("incomplete_observation")
    return rows


def replay(rows, sample, repeat, budget=2, menu=("S02", "S04")):
    """One episode. Bind specimen/repeat outside the model and pass only a tool proxy."""
    if (
        type(budget) is not int
        or budget <= 0
        or type(repeat) is not int
        or repeat not in (1, 2, 3)
    ):
        raise ValueError("invalid_assignment")
    if not menu or len(set(menu)) != len(menu) or not set(menu) <= set(CODES[:8]):
        raise ValueError("invalid_menu")
    # Validate the entire pool before assigning a blind specimen. A missing value
    # or an invalid repeat must not itself identify a material.
    samples = {r["sample"] for r in rows}
    lookup = {
        (r["sample"], r["condition"], r["repeat"]): r["ratio"]
        for r in rows
        if r["valid"] and r["condition"] in menu
    }
    if sample not in samples or any(
        (s, c, i) not in lookup for s in samples for c in menu for i in (1, 2, 3)
    ):
        raise ValueError("unbalanced_menu")

    def query(code):
        nonlocal budget
        if not isinstance(code, str) or code not in menu:
            return {"status": "invalid", "remaining": budget}
        if budget == 0:
            return {"status": "exhausted", "remaining": 0}
        budget -= 1
        return {
            "status": "measured",
            "condition": code,
            "ratio": round(lookup[sample, code, repeat], 2),
            "remaining": budget,
        }

    return {"menu": [condition(c) for c in menu], "budget": budget}, query


def summarize(catalog, rows, audits):
    groups = defaultdict(list)
    samples = sorted({r["sample"] for r in rows})
    valid = [r for r in rows if r["valid"]]
    for r in valid:
        groups[r["sample"], r["condition"]].append(r)

    def within(r):
        return abs(r["normal_N"] / r["load_N"] - 1) <= 0.25

    def m(group, field):
        return round(median(r[field] for r in group), 5)

    pairs = []
    press = []
    for s in samples:
        for a, b in (("S01", "S03"), ("S02", "S04"), ("S05", "S07"), ("S06", "S08")):
            low, high = groups[s, a], groups[s, b]
            if min(len(low), len(high)) < 2:
                continue
            l2, h2 = ([r for r in g if within(r)] for g in (low, high))
            pair = {
                "sample": s,
                "low": a,
                "high": b,
                "n_low": len(low),
                "n_high": len(high),
                "ratio_low": m(low, "ratio"),
                "ratio_high": m(high, "ratio"),
                "drag_low_N": m(low, "drag_N"),
                "drag_high_N": m(high, "drag_N"),
                "normal_low_N": m(low, "normal_N"),
                "normal_high_N": m(high, "normal_N"),
                "strict_n_low": len(l2),
                "strict_n_high": len(h2),
                "strict_ratio_drop": m(l2, "ratio") > m(h2, "ratio")
                if min(len(l2), len(h2)) >= 2
                else None,
            }
            pairs.append(pair)
        low, high = groups[s, "P01"], groups[s, "P02"]
        if min(len(low), len(high)) >= 2:
            press.append(
                {
                    "sample": s,
                    "delta_mm": round(m(high, "depth_mm") - m(low, "depth_mm"), 4),
                    "n_low": len(low),
                    "n_high": len(high),
                }
            )
    present = {(r["sample"], r["condition"], r["repeat"]) for r in rows}
    missing = [
        (s, c, i)
        for s in samples
        for c in CODES
        for i in (1, 2, 3)
        if (s, c, i) not in present
    ]
    return {
        "kind": "local_force_motion_replay",
        "catalog": catalog,
        "n_specimens": len(samples),
        "n_records": len(rows),
        "n_valid": len(valid),
        "n_missing_complete_flag": sum(
            "complete_flag" in a and a["complete_flag"] is None for a in audits
        ),
        "valid_by_mode": {
            k: sum(r["condition"].startswith(k) for r in valid) for k in "SPTL"
        },
        "reasons": dict(Counter(a["reason"] for a in audits if a["reason"])),
        "missing": missing,
        "slide_pairs": pairs,
        "press_pairs": press,
        "ratio_drop_count": sum(p["ratio_high"] < p["ratio_low"] for p in pairs),
        "drag_rise_count": sum(p["drag_high_N"] > p["drag_low_N"] for p in pairs),
        "strict_pairs": sum(p["strict_ratio_drop"] is not None for p in pairs),
        "strict_drop_count": sum(p["strict_ratio_drop"] is True for p in pairs),
        "speed_medians": [
            {"target_mm_s": v, "actual_mm_s": m(group, "actual_speed_mm_s")}
            for v in (2, 4)
            if (group := [r for r in valid if r["speed_mm_s"] == v])
        ],
        "warnings": [
            "本地采集记录与发布目录未作身份映射，目录行数不计入可回放数。",
            "仅限本地样本探索性回放，不支持未见皮革泛化或模型排名。",
            "ratio 是轴向阻力与法向力之比。深度按同件做载荷差，均非标定材料常数。",
            "条件编号指名义工况。控制速度、载荷存在实测偏差。",
        ],
    }


def write_json(name, data):
    (OUT / (name + ".json")).write_text(
        json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=SCI)
    parser.add_argument(
        "--catalog", type=Path, default=Path.home() / "Downloads/LeatherLib_catalog.zip"
    )
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.summary_only:
        rows = read_records()
        audit = json.loads((OUT / "audit.json").read_text())
        catalog = json.loads((OUT / "summary.json").read_text())["catalog"]
    else:
        catalog, jobs = inventory(
            args.root, args.catalog if args.catalog.is_file() else None
        )
        rows, audit = ingest(jobs)
        if not any(r["valid"] for r in rows):
            raise ValueError("no valid records")
        write_json("records", rows)
        write_json("audit", audit)
        read_records()
    summary = summarize(catalog, rows, audit)
    write_json("summary", summary)
    print(
        json.dumps(
            {k: v for k, v in summary.items() if k not in ("slide_pairs", "warnings")},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
