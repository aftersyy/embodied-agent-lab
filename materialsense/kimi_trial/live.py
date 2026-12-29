"""Read public trace fields only. This optional viewer never sees any credential."""

import json
import shutil
import time
from pathlib import Path

from .connect import OUT


def publish():
    folder = OUT / "raw"
    data = []
    for f in sorted(folder.glob("*/*/*/trace.json"), key=lambda f: f.stat().st_mtime):
        t = json.loads(f.read_text())
        s = t["steps"]
        shown = []
        for x in s:
            shown.append(
                {
                    "tool": x["tool"],
                    "basis": x["args"].get("basis"),
                    "intent": x["args"].get("intent"),
                    "jpg": x.get("jpg"),
                    "video": x.get("video"),
                    "state": x.get("reply", {}).get("status", "执行中"),
                }
            )
        done = t["status"] == "done"
        data.append(
            {
                "path": str(f.parent.relative_to(OUT)),
                "level": t["runtime"]["level"],
                "case": t["runtime"]["case"],
                "k": int(t["id"]),
                "done": done,
                "passed": done and t["grade"]["correct"],
                "status": t["status"],
                "steps": shown,
                "tokens": t["runtime"].get("tokens", {}).get("totalTokens"),
                "started": t["started"],
            }
        )
    n = len(
        {
            (t["level"], t["case"])
            for t in data
            if t["passed"] or (t["done"] and t["k"] == 3)
        }
    )
    tmp = OUT / ".live.tmp"
    tmp.write_text("render(" + json.dumps([n, data], ensure_ascii=False) + ")")
    tmp.replace(OUT / "live.js")
    return n == 9


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("live.html"), OUT / "live.html")
    for _i in range(2700):
        if publish():
            break
        time.sleep(1)
