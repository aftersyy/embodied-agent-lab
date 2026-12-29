"""Validate the final report and collect only public benchmark evidence for local review."""

import csv
import json
import os
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .protocol import OUTPUT as OUT
from .protocol import V4
from .report import FAMS, MODES, TITLES, write

HERE = Path(__file__).parent


def csvrows(name):
    with (OUT / name).open(encoding="utf-8-sig") as fp:
        return list(csv.DictReader(fp))


def finish():
    os.umask(0o077)
    audit = json.loads((OUT / "audit.json").read_text())
    assert (
        audit["complete"]
        and audit["ok"]
        and audit["verified"] == audit["unique_threads"] == 468
        and audit["paired_verified"] == 156
    )
    d = json.loads((OUT / "results.json").read_text())
    rows = d["rows"]
    steps = csvrows("steps.csv")
    raw = csvrows("episodes.csv")
    assert len(raw) == len(rows) == 468
    assert len(steps) == sum(len(r["steps"]) for r in rows)
    assert len({r["thread"] for r in rows}) == 468
    assert all(s["compliance"] in ("100", "0") for s in steps)
    assert all(s["compliance_reason"] for s in steps if s["compliance"] == "0")
    assert all(
        json.loads(s["why"]) for s in steps if s["score"] and float(s["score"]) < 100
    )
    assert all(r["sealed"] for r in rows)
    assert all(
        "未完成" not in (OUT / filename).read_text() for filename in ["radar.svg"]
    )
    assert "__PILOT_JSON__" not in (OUT / "index.html").read_text()
    joint = {}
    for r in rows:
        pair = (r["protocol"], r["instructions"], r["opening"])
        assert joint.setdefault(r["slot"], pair) == pair
    assert len(joint) == 156
    summary = {(r["family"], r["task"], r["mode"]): r for r in d["summary"]}
    starts = [datetime.fromisoformat(r["started"]) for r in rows]
    ends = [a + timedelta(seconds=r["cost"]["seconds"]) for a, r in zip(starts, rows)]
    all_secs = (max(ends) - min(starts)).total_seconds()
    extra = d["interruptions"]
    known = sum(i["known_tokens"] for i in extra)
    used = sum(r["cost"]["tokens"] for r in rows)
    assert sum(int(r["tokens"]) for r in raw) == used
    for f in FAMS:
        for t in MODES:
            group = [r for r in raw if r["family"] == f and r["task"] == TITLES[t]]
            for m in ["ALL", "MAIN", *MODES[t]]:
                g = [
                    x
                    for x in group
                    if m == "ALL"
                    or x["mode"] == m
                    or m == "MAIN"
                    and x["mode"] in ("A", "B")
                ]
                s = summary[f, t, m]
                assert len(g) == s["n"]
                assert sum(int(x["quality"]) for x in g) == s["success"]
                assert sum(int(x["tokens"]) for x in g) == s["tokens"]
                assert abs(sum(float(x["seconds"]) for x in g) - s["seconds"]) < 0.001
    stats = {
        "episodes": len(rows),
        "pairs": len(joint),
        "steps": len(steps),
        "scored": sum(bool(s["score"]) for s in steps),
        "NoScore": sum(not s["score"] for s in steps),
        "tokens": used,
        "interrupted_known_tokens": known,
        "interrupted_count": len(extra),
        "start": min(starts).isoformat(),
        "end": max(ends).isoformat(),
        "wall_seconds": round(all_secs, 2),
        "threads": len({r["thread"] for r in rows}),
    }
    print(stats)
    write("delivery.json", json.dumps(stats, ensure_ascii=False, indent=2))
    files = [
        (f, OUT / f)
        for f in [
            "index.html",
            "radar.png",
            "radar.svg",
            "summary.csv",
            "episodes.csv",
            "steps.csv",
            "paired.csv",
            "diagnostics.csv",
            "interruptions.csv",
            "results.json",
            "audit.json",
            "delivery.json",
            "d10-reference.csv",
            "结论.md",
        ]
    ]
    files.extend(
        [("评分说明.md", HERE / "score.md"), ("pilot.csv", V4 / "plan/pilot.csv")]
    )
    files.extend(
        (str(p.relative_to(OUT)), p)
        for f in FAMS
        for p in sorted((OUT / f / "runs").glob("V4-*.json"))
    )
    # Include public actions, receipts and metered usage from interrupted attempts only.
    for x in extra:
        folder = OUT / x["folder"]
        for n in ["log.jsonl", "reason.txt", "context-checks.jsonl", "usage.jsonl"]:
            p = folder / n
            if p.is_file():
                files.append((str(p.relative_to(OUT)), p))
    tmp = OUT / "MaterialSense-v4-pilot.tmp"
    with ZipFile(tmp, mode="w", compression=ZIP_DEFLATED, compresslevel=6) as z:
        lines = []
        for name, path in files:
            content = path.read_bytes()
            lines.append(sha256(content).hexdigest() + "  " + name)
            z.writestr(name, content)
        z.writestr("SHA256SUMS.txt", "\n".join(lines) + "\n")
    with ZipFile(tmp) as z:
        assert z.testzip() is None
        assert sum("/runs/" in name for name in z.namelist()) == 468
    tmp.replace(OUT / "MaterialSense-v4-pilot.zip")


if __name__ == "__main__":
    finish()
