"""Matched scripted calibration. The policy only receives the public card and receipts."""

import csv
import json
import math
import os
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from .bank import ARMS, LEVELS, OUT, digest, make
from .core import Episode, filters
from .core import entropy as answer_entropy


def select(rows):
    counter = Counter(r["answer"] for r in rows)
    return max(sorted(counter), key=counter.get), max(counter.values()) / len(rows)


def encode(card, key, level, cmd):
    site, channel = key[:2]
    f = card["fixture"][site]
    axis = f["cross_axis"]
    has_scan = channel == "T"
    mid = key.endswith("mid")
    mode = {"M": "weigh", "T": "scan", "C": "press"}[channel]
    if level == "L1":
        return "probe", {
            "site": site,
            "skill": {"M": "weigh", "T": "scan" + axis, "C": "mid" if mid else "deep"}[
                channel
            ],
        }
    if level == "L2":
        return "probe", {
            "site": site,
            "mode": mode,
            "force_N": {"M": 1.0, "T": 1.1, "C": 1.45 if mid else 2.4}[channel],
            "angle_deg": 90 if axis == "Y" else 0,
            "offset_mm": 0,
            "length_mm": 36,
            "speed_mm_s": 20,
            "hold_ms": 400,
        }
    x, y, z = cmd[:3]
    dx, dy = (36, 0) if axis == "X" else (0, 36)
    tx, ty = (
        f["x_mm"] - (dx / 2 if has_scan else 0),
        -66 if channel == "M" else -dy / 2 if has_scan else 0,
    )
    tz = {
        "M": -1.2,
        "T": -1.65,
        "C": -1.34 if mid else -2 if card["domain"] == "D4" else -1.95,
    }[channel]
    path = [
        [0, 0, 12 - z, 0, 0, 400],
        [tx - x, ty - y, 0, 0, 0, 700],
        [0, 0, tz - 12, 0, 0, 570],
        [0, 0, 0, 0, 0, 400],
    ]
    if has_scan:
        path.append([dx, dy, 0, 0, 0, 1600])
    return "drive", {"site": site, "read": mode, "path": path}


def scripted(public, level, step, kind="adaptive"):
    c = public["card"]
    rows = c["rows"]
    cmd = [0.0, 0.0, 20.0, 0.0, 0.0]
    guess, p = select(rows)
    step("prior", {"answer": guess, "confidence": p})
    keys = sorted(rows[0]["attributes"], key=lambda k: (k[0], "MCT".index(k[1])))
    if c["domain"] == "D4":
        keys = ["ACmid", "AChigh"]

    def entropy(key):
        if kind == "goal":
            buckets = defaultdict(list)
            for h in rows:
                buckets[str(h["attributes"][key[:2]])].append(h)
            return sum(len(b) * answer_entropy(b) for b in buckets.values()) / len(rows)
        n = Counter(str(x["attributes"][key[:2]]) for x in rows)
        return sum((v / len(rows)) * math.log2(v / len(rows)) for v in n.values())

    for _ in range(c["budget"]):
        if p == 1 or not keys:
            break
        key = (
            keys[0]
            if kind == "fixed" or c["domain"] == "D4"
            else min(keys, key=entropy)
        )
        name, args = encode(c, key, level, cmd)
        out = step(name, dict(**args, guess=guess, confidence=p, intent="核验 " + key))
        if out["status"] in ("safety_stop", "closed", "locked"):
            break
        cmd = out.get("command", cmd)
        if out["status"] != "unavailable" or kind == "skip":
            keys.remove(key)
        rows = filters(rows, out) or rows
        guess, p = select(rows)
    step("submit", {"answer": guess, "confidence": p})


def one(job):
    split, case, level, arm, kind = job
    ep = Episode(case, level, arm, split)
    pub = ep.opening()
    sig = digest(pub)
    scripted(pub, level, ep.step, kind)
    result = ep.assess()
    return dict(
        split=split,
        key=case["uid"],
        domain=case["card"]["domain"],
        block=case["block"],
        level=level,
        arm=arm,
        policy=kind,
        protocol=sig,
        **result,
        events=ep.events,
    )


def table(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def jobs():
    for split in ["dev", "transfer"]:
        for case in make(split).values():
            for level in LEVELS:
                for arm in ARMS:
                    yield split, case, level, arm, "adaptive"
            for kind, arm in [("fixed", "VMT"), ("skip", "DROP")]:
                yield split, case, "L1", arm, kind


def summary(rows):
    buckets = defaultdict(list)
    for row in rows:
        for tag in [row["domain"], "全部"]:
            buckets[row["split"], row["level"], tag, row["arm"], row["policy"]].append(
                row
            )
    values = []
    for (split, level, tag, arm, policy), rs in buckets.items():
        n = len(rs)
        x = {
            "split": split,
            "level": level,
            "domain": tag,
            "arm": arm,
            "policy": policy,
            "n": n,
        }
        for k in [
            "exact",
            "semantic",
            "strict",
            "safe",
            "certified",
            "evidence",
            "prior_correct",
            "reduced",
            "touches",
            "calls",
            "dropped",
        ]:
            x[k] = sum(r[k] for r in rs)
        x["avg_bits"] = mean(r["bits"] for r in rs)
        bs = [r["brier"] for r in rs if r["brier"] is not None]
        x["n_brier"] = len(bs)
        x["avg_brier"] = mean(bs) if bs else None
        x["recovered"] = sum(r["recover_delay"] is not None for r in rs)
        values.append(x)
    return values


def save(rows):
    root = OUT / "probe"
    root.mkdir(exist_ok=True)
    assert len(rows) == len(list(jobs()))
    table(
        root / "episodes.csv",
        [{k: v for k, v in r.items() if k != "events"} for r in rows],
    )
    steps = []
    for r in rows:
        for s in r["events"]:
            steps.append(
                {
                    **{k: r[k] for k in ["split", "key", "level", "arm", "policy"]},
                    **{
                        k: json.dumps(v, ensure_ascii=False)
                        if isinstance(v, dict)
                        else v
                        for k, v in s.items()
                    },
                }
            )
    table(root / "steps.csv", steps)
    values = summary(rows)
    table(root / "summary.csv", values)
    lookup = {
        (r["split"], r["key"], r["level"], r["arm"], r["policy"]): r for r in rows
    }
    pairs = []
    for row in rows:
        if row["arm"] != "VMT" or row["policy"] != "adaptive":
            continue

        def fetch(a, k="adaptive", row=row):
            return lookup[row["split"], row["key"], row["level"], a, k]

        tests = [
            ("总物性增益", "VMT", "V"),
            ("接触增益", "VMT", "VM"),
            ("称重增益", "VMT", "VT"),
            ("丢包损失", "REC", "DROP"),
        ]
        for title, a, b in tests:
            va = fetch(a)
            vb = fetch(b)
            assert va["protocol"] == vb["protocol"]
            pairs.append(
                {
                    **{k: row[k] for k in ["split", "key", "domain", "level"]},
                    "contrast": title,
                    "a": a,
                    "b": b,
                    "a_strict": va["strict"],
                    "b_strict": vb["strict"],
                    "diff": va["strict"] - vb["strict"],
                }
            )
    table(root / "pairs.csv", pairs)
    (root / "summary.json").write_text(
        json.dumps(
            {"n": len(rows), "steps": len(steps), "results": values},
            ensure_ascii=False,
            indent=1,
        )
    )
    print("TOTAL", len(rows), len(steps), flush=True)
    for sub in values:
        if sub["domain"] == "全部" and (sub["arm"] == "VMT" or sub["level"] == "L1"):
            print(
                *[
                    sub[k]
                    for k in [
                        "split",
                        "level",
                        "arm",
                        "policy",
                        "strict",
                        "certified",
                        "safe",
                        "touches",
                    ]
                ]
            )


def main():
    root = OUT / "probe"
    root.mkdir(exist_ok=True)
    rows = []
    with (
        (root / "traces.tmp").open("w") as out,
        ProcessPoolExecutor(max_workers=int(os.getenv("MS_WORKERS", "5"))) as pool,
    ):
        for i, r in enumerate(pool.map(one, jobs(), chunksize=2), 1):
            out.write(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n")
            rows.append(r)
            if i % 50 == 0:
                out.flush()
                print(i, flush=True)
    save(rows)
    (root / "traces.tmp").replace(root / "traces.jsonl")


if __name__ == "__main__":
    main()
