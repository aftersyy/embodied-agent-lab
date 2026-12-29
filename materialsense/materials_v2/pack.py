"""A report-only archive with session identifiers removed. Excludes the private task bank."""

import csv
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from materials_v2.run import DEFAULT, read


def main(root=DEFAULT):
    zpath = root.parent / "MaterialSense-V2-Astra-High.zip"
    static = [
        "index.html",
        "results.js",
        "radar.png",
        "radar-tasks.png",
        "报告.md",
        "summary.json",
        "manifest.json",
        "audit.json",
        "stress/manifest.json",
        "stress/audit.json",
        "sensitivity.csv",
        "questions.csv",
        "tasks.csv",
        "levels.csv",
        "attempts.csv",
        "steps.csv",
        "vision.csv",
        "grasp.csv",
        "branches.csv",
    ]

    def valid(s):
        return str(Path.home()) not in s and not re.search(
            r"[0-9a-f]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[0-9a-f]{12}|call_[a-f0-9]{20,}",
            s,
        )

    with ZipFile(zpath, "w", ZIP_DEFLATED, compresslevel=5) as z:
        folder = "MaterialSense-V2/"
        z.writestr(
            folder + "打开说明.txt",
            "完整解压后打开 index.html。可离线查看图表、各次视频、公开操作依据与原始测量。应用报文中的会话、轮次和调用标识已替换。工程与盲测答案库单独存放。",
        )
        for f in static:
            if not f.endswith(".png"):
                assert valid((root / f).read_text()), f
            z.write(root / f, folder + f)
        with (root / "attempts.csv").open(encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                rel = row["path"] + "/"
                path = root / rel
                tr = read(path / "trace.json")
                z.write(path / "board.jpg", folder + rel + "board.jpg")
                wire = (path / "wire.jsonl").read_text()
                swap = {
                    json.loads(wire.splitlines()[1])["data"]["threadId"]: "session-"
                    + row["level"]
                    + "-"
                    + row["case"]
                    + "-"
                    + row["attempt"]
                }
                for index, e in enumerate(tr["events"]):
                    if "turn_id" in e:
                        swap[e["turn_id"]] = "episode-" + str(index)
                for i, s in enumerate(tr["steps"]):
                    swap[s["id"]] = "request-" + str(i + 1)
                    for key in ["video", "csv", "jpg"]:
                        if key in s:
                            z.write(path / s[key], folder + rel + s[key])
                for name in ["trace.json", "wire.jsonl"]:
                    raw = (path / name).read_text()
                    for old, new in swap.items():
                        raw = raw.replace(old, new)
                    assert valid(raw), (rel, name)
                    z.writestr(folder + rel + name, raw)
    with ZipFile(zpath) as z:
        assert z.testzip() is None
        assert sum(f.endswith("trace.json") for f in z.namelist()) == 146
        print(zpath, zpath.stat().st_size, len(z.namelist()))


if __name__ == "__main__":
    main()
