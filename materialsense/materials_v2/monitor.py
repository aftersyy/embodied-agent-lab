"""Read-only projection of model-visible live activity. Offline HTML, no sockets."""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def emit(path):
    num = len(json.loads((path / "private.json").read_text()))
    grouped = {}
    term = []
    live = []
    used = 0
    for p in sorted(path.glob("L?/D*-??/?/trace.json")):
        run = p.parent.relative_to(path).as_posix()
        r = json.loads(p.read_text())
        level, key, numa = run.split("/")
        if r["status"] == "error":
            continue
        entry = dict(
            path=run,
            lvl=level,
            key=key,
            k=numa,
            started=r["started"][11:19],
            status=r["status"],
            prompt=r["config"]["prompt"],
            steps=[
                {
                    k: v
                    for k, v in s.items()
                    if k in ["tool", "args", "reply", "jpg", "video"]
                }
                for s in r["steps"]
            ],
            duration=r["duration"],
            mtime=p.stat().st_mtime,
            has_image=(p.parent / "board.jpg").exists(),
        )
        if r["status"] == "done":
            entry.update(
                passed=r["grade"]["correct"],
                reason=r["grade"]["reason"],
                tokens=r["runtime"]["tokens"]["totalTokens"],
            )
            used += entry["tokens"]
            term.append(entry)
            if entry["passed"] or numa == "3":
                grouped[(level, key)] = entry
        else:
            live.append(entry)
    term.sort(key=lambda e: e["mtime"], reverse=True)
    live.sort(key=lambda e: e["mtime"], reverse=True)
    stats = {
        l: [
            sum(1 for k in grouped if k[0] == l),
            sum(1 for k, e in grouped.items() if k[0] == l and e["k"] == "1"),
        ]
        for l in ["L1", "L2", "L3"]
    }
    data = dict(
        stats=stats,
        done=len(grouped),
        total=num * 3,
        attempts=len(term),
        tokens=used,
        live=live,
        recent=term[:10],
        now=datetime.now().strftime("%H:%M:%S"),
    )
    tmp = path / "live.tmp"
    tmp.write_text("window.update(" + json.dumps(data, ensure_ascii=False) + ")")
    tmp.replace(path / "live.js")
    return len(grouped) == num * 3


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument(
        "--root", type=Path, default=ROOT.parent / "output/benchmark/v2-astra-high"
    )
    a.add_argument("--watch", action="store_true")
    args = a.parse_args()
    (args.root / "live.html").write_bytes((ROOT / "monitor.html").read_bytes())
    while not emit(args.root) and args.watch:
        time.sleep(3)
