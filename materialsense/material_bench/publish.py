"""Build a local, file:// compatible dashboard. No server or external dependencies."""

import argparse
import csv
import json
import shutil
import time
from pathlib import Path
from statistics import mean

from live.match import write_json
from material_bench import challenge
from material_bench.grade import aggregate
from material_bench.spec import EXTRA, LABELS, NAMES, PRIMARY

HERE = Path(__file__).resolve().parent


def dumpcsv(path, rows):
    if not rows:
        return
    tmp = path.with_suffix(".part")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, fieldnames=rows[0])
        out.writeheader()
        out.writerows(rows)
    tmp.replace(path)


def export(root, rows):
    results = []
    calls = []
    for r in rows:
        g = r.get("grade")
        if not g:
            continue
        prefix = dict(
            id=r["id"],
            family=r["family"],
            main=int(r["family"] in PRIMARY),
            model=r["runtime"]["model"],
            effort=r["runtime"]["effort"],
        )
        results.append(
            dict(
                **prefix,
                submitted=g["submitted"],
                expected=g["expected"],
                correct=int(g["correct"]),
                grounded=int(g["correct"] and not g["missing"]),
                score=g["score"],
                accuracy_points=g["parts"][0],
                evidence_points=g["parts"][1],
                efficiency_points=g["parts"][2],
                missing=" ".join(g["missing"]),
                budget=r["budget"],
                spent=g["spent"],
                floor=g["floor"],
                invalid=g["invalid"],
                confidence=g["confidence"],
                absolute_error_mm=g["absolute_error_mm"],
                seconds=r["duration"],
                tokens=r["runtime"].get("tokens", {}).get("totalTokens"),
                diagnosis=g["diagnosis"],
                robust=g.get("robust"),
                routed=g.get("routed"),
                identified=g.get("identified"),
                relative_path=r["path"],
            )
        )
        for i, s in enumerate(r["steps"], 1):
            args = s["args"]
            o = s["reply"]
            calls.append(
                dict(
                    **prefix,
                    step=i,
                    tool=s["tool"],
                    site=args.get("site"),
                    basis=args.get("basis"),
                    intent=args.get("intent"),
                    answer=args.get("answer"),
                    confidence=args.get("confidence"),
                    cost=s["cost"],
                    remaining=o.get("remaining"),
                    status=o["status"],
                    compression_mm=o.get("compression_mm"),
                    hold_N=o.get("hold_N"),
                    normal_N=o.get("normal_N"),
                    tangent_N=o.get("tangent_N"),
                    call_at_s=s["t"],
                    returned_at_s=s["end"],
                    csv=s.get("csv"),
                    snapshot=s.get("jpg"),
                    video=s.get("video"),
                )
            )
    dumpcsv(root / "scores.csv", results)
    dumpcsv(root / "steps.csv", calls)


def build(root):
    meta = json.loads((root / "private.json").read_text())
    rows = []
    private = root / "challenge" / "private.json"
    extra = private.exists() and (private.parent / "manifest.json").exists()
    if extra:
        meta["trials"].update(json.loads(private.read_text())["trials"])
    for key, p in meta["trials"].items():
        path = ("challenge/" if p["case"]["family"] in challenge.TRACKS else "") + key
        f = root / path / "trace.json"
        c = p["case"]
        r = {k: c[k] for k in ["id", "block", "family", "task", "budget"]}
        r.update(status="pending", steps=[], path=path)
        if f.is_file():
            r.update(json.loads(f.read_text()))
            if r["status"] == "done":
                r["reference"] = p["ref"]["readings"]
        rows.append(r)
    stats = aggregate(rows)
    stats.update(
        finished=sum(r["status"] == "done" for r in rows),
        errors=sum(r["status"] == "error" for r in rows),
    )
    stats["groups"] = {}
    for fam in dict.fromkeys(r["family"] for r in rows):
        done = [r for r in rows if r["family"] == fam and r.get("grade")]
        if not done:
            continue
        gs = [r["grade"] for r in done]
        stats["groups"][fam] = dict(
            n=len(done),
            correct=sum(g["correct"] for g in gs),
            grounded=sum(g["correct"] and not g["missing"] for g in gs),
            score=round(mean(g["score"] for g in gs), 2),
            avg_spent=round(mean(g["spent"] for g in gs), 3),
            seconds=round(mean(r["duration"] for r in done), 3),
        )
    audit = root / "audit.json"
    obj = dict(
        primary=PRIMARY,
        extra=EXTRA,
        names={**NAMES, **challenge.NAMES},
        labels={**LABELS, **challenge.LABELS},
        ch=challenge.TRACKS if extra else [],
        version=meta["version"],
        seed=meta["seed"],
        stats=stats,
        rows=rows,
        audit=json.loads(audit.read_text()) if audit.exists() else None,
    )
    write_json(root / "summary.json", stats)
    export(root, rows)
    temp = root / "data.new"
    temp.write_text(
        "window.materialUpdate("
        + json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        + ");\n"
    )
    temp.replace(root / "data.js")
    if (HERE / "viewer.html").exists():
        shutil.copyfile(HERE / "viewer.html", root / "index.html")
        if extra:
            (root / "compare.html").write_text(
                '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>策略对照</title><a href="index.html#compare1">查看策略对照</a><script>location.replace("index.html#compare1")</script></html>'
            )
    return stats["finished"] == len(rows)


def watch(root):
    last = None
    while True:
        state = {
            f: f.stat().st_mtime_ns
            for f in [
                *root.glob("*/trace.json"),
                *root.glob("challenge/*/trace.json"),
                HERE / "viewer.html",
                root / "audit.json",
            ]
            if f.exists()
        }
        if state != last and (root / "manifest.json").exists():
            last = state
            if build(root):
                return
        time.sleep(0.65)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--watch", action="store_true")
    args = ap.parse_args()
    if args.watch:
        watch(args.root)
    else:
        build(args.root)
