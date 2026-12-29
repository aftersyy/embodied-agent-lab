"""Offline review pack. Preserve images and tool calls, mask session identifiers."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from levels.run import DEFAULT


def pack(root):
    files = [
        "radar.png",
        "radar-tasks.png",
        "summary.json",
        "index.html",
        "audit.json",
        "results.js",
        "levels.csv",
        "questions.csv",
        "tasks.csv",
        "attempts.csv",
    ]
    rows = json.loads((root / "cases.json").read_text())
    swap = {}
    dest = root.parent / "MaterialSense-Astra-High.zip"
    for r in rows:
        for a in r["history"]:
            p = a["path"]
            records = [
                json.loads(s)
                for s in (root / p / "wire.jsonl").read_text().splitlines()
            ]
            swap[records[1]["data"]["threadId"]] = "session-" + p
            trace = json.loads((root / p / "trace.json").read_text())
            for event in trace["events"]:
                if event.get("turn_id"):
                    swap[event["turn_id"]] = "turn-" + p
            files.extend(
                p + "/" + name for name in ["board.jpg", "trace.json", "wire.jsonl"]
            )
            for i, s in enumerate(trace["steps"]):
                swap[s["id"]] = "call-" + p + "-" + str(i + 1)
                files.extend(
                    p + "/" + s[key] for key in ("video", "csv", "jpg") if s.get(key)
                )
    with ZipFile(dest, "w", ZIP_DEFLATED, compresslevel=4) as z:
        z.write(Path(__file__).parent / "README.md", "MaterialSense/评测说明.md")
        z.writestr(
            "MaterialSense/打开说明.txt",
            "完整解压后打开 index.html。无需联网。整局报文已替换会话与调用标识。",
        )
        for f in files:
            name = "MaterialSense/" + f
            if f.endswith((".js", ".json", ".jsonl")):
                data = (root / f).read_text()
                for k, v in swap.items():
                    if k in data:
                        data = data.replace(k, v)
                assert str(Path.home()) not in data
                z.writestr(name, data)
            else:
                z.write(root / f, name)
    with ZipFile(dest) as z:
        assert z.testzip() is None
    print(dest, dest.stat().st_size)


if __name__ == "__main__":
    pack(DEFAULT)
