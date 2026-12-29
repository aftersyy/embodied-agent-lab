"""Build a portable version of only the audited reports and the linked media."""

import csv
import json
import re
import zipfile
from collections import defaultdict
from math import isclose
from pathlib import Path
from statistics import mean

from .plan import OUTPUT, TASKS


def verify(result):
    checks = result["checks"]
    assert checks["threads"] == len(result["eps"])
    assert sum(e["sessions"] for e in checks["totals"].values()) == len(result["eps"])
    with (OUTPUT / "isolation.csv").open(encoding="utf-8-sig") as stream:
        traces = list(csv.DictReader(stream))
    assert len({z["会话摘要"] for z in traces}) == len(traces) == checks["threads"]
    public = defaultdict(set)
    for z in traces:
        public[z["层级"], z["题目"]].add(z["公开协议指纹"])
    assert set(public) == set(TASKS) and all(len(a) == 1 for a in public.values())
    for name, a in result["averages"].items():
        units = [u for u in result["units"] if u["family"] == name]
        assert {(u["level"], u["key"]) for u in units} == set(TASKS)
        episodes = [result["eps"][ref] for u in units for ref in u["refs"]]
        audit = checks["totals"][name]
        assert len(episodes) == a["attempts"] == audit["sessions"]
        assert sum(len(e["steps"]) for e in episodes) == a["calls"] == audit["steps"]
        assert sum(e["tokens"] for e in episodes) == a["tokens"] == audit["tokens"]
        assert isclose(sum(e["seconds"] for e in episodes), a["seconds"])
        assert sum(e["ok"] for e in episodes) == a["ok"]
        assert sum(e["ok"] and e["attempt"] == 1 for e in episodes) == a["first"]
        assert isclose(mean(100 * u["ok"] / len(u["refs"]) for u in units), a["rate"])
        assert all(len(u["refs"]) == 3 or u["ok"] for u in units)
        assert all(isclose(e["tokens"], e["input"] + e["output"]) for e in episodes)


def pack():
    final = OUTPUT.parent / "MaterialSense-D1-D7.zip"
    staging = final.with_suffix(".partial")
    result = json.loads((OUTPUT / "comparison.json").read_text())
    assert result["complete"] and len(result["units"]) == 360
    verify(result)
    assets = set()

    def check_file(p):
        assert (
            p.is_file() and p.stat().st_size > 0 and p.resolve().is_relative_to(OUTPUT)
        )
        assets.add(p)

    for ref, e in result["eps"].items():
        check_file(OUTPUT / "media" / ref / "board.jpg")
        for s in e["steps"]:
            for k in ["video", "csv", "jpg"]:
                if k in s:
                    check_file(OUTPUT / "media" / ref / s[k])
    names = [
        "index.html",
        "overview.csv",
        "report.md",
        "comparison.json",
        "audit.json",
        "plan.json",
        "levels.csv",
        "cases.csv",
        "attempts.csv",
        "steps.csv",
        "ledger.csv",
        "domains.csv",
        "rules.csv",
        "requests.csv",
        "request-map.csv",
        "tail.csv",
        "behavior.csv",
        "losses.csv",
        "usage.csv",
        "infrastructure.csv",
        "isolation.csv",
        "radar.png",
        "radar-loss.png",
        "tasks.png",
        "tasks-loss.png",
        "sample-steps.png",
        "case-D5-10.png",
    ]
    for fn in names:
        check_file(OUTPUT / fn)
        if not fn.endswith(".png"):
            raw = (OUTPUT / fn).read_bytes()
            assert not re.search(
                rb"\bsk-[a-zA-Z0-9_-]{20,}|Bearer [a-zA-Z0-9_.-]{24,}", raw
            ), fn
            assert b"/Users/" not in raw, fn
    with (OUTPUT / "request-map.csv").open(encoding="utf-8-sig") as file:
        records = list(csv.DictReader(file))
        assert len(records) == sum(
            t.get("gated", 0) for t in result["checks"]["totals"].values()
        )
        assert sum(int(r["总Token"]) for r in records) == sum(
            result["averages"][f]["tokens"] for f in ["kimi", "deepseek"]
        )
    with zipfile.ZipFile(staging, "w") as z:
        for p in sorted(assets):
            rel = p.relative_to(OUTPUT)
            compressed = p.suffix not in (".mp4", ".png", ".jpg")
            z.write(
                p,
                Path("MaterialSense-D1-D7") / rel,
                compress_type=zipfile.ZIP_DEFLATED
                if compressed
                else zipfile.ZIP_STORED,
                compresslevel=4 if compressed else None,
            )
    with zipfile.ZipFile(staging) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(assets)
    staging.replace(final)
    print(final, len(assets), final.stat().st_size)


if __name__ == "__main__":
    pack()
