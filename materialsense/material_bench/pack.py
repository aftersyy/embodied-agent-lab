"""Portable review copy. Whitelist artifacts and pseudonymize session identifiers."""

import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def pack(root):
    dest = root.parent / (root.name + "-回放包.zip")
    files = [
        "index.html",
        "data.js",
        "audit.json",
        "summary.json",
        "manifest.json",
        "scores.csv",
        "steps.csv",
    ]
    if (root / "compare.html").exists():
        files += ["compare.html", "challenge/manifest.json"]
    payload = (
        (root / "data.js")
        .read_text()
        .removeprefix("window.materialUpdate(")
        .removesuffix(");\n")
    )
    rows = json.loads(payload)["rows"]
    swap = {}
    for r in rows:
        key = r["id"]
        base = r["path"] + "/"
        assert r["status"] == "done"
        files += [base + "trace.json", base + "wire.jsonl"]
        if r["config"].get("board"):
            files.append(base + r["config"]["board"])
        events = [
            json.loads(s) for s in (root / base / "wire.jsonl").read_text().splitlines()
        ]
        swap[events[1]["data"]["threadId"]] = "thread-" + key
        for e in r["events"]:
            if e.get("turn_id"):
                swap[e["turn_id"]] = "turn-" + key
        for i, s in enumerate(r["steps"], 1):
            swap[s["id"]] = key + "-call-" + str(i)
            for k in ("jpg", "video", "csv"):
                if k in s:
                    files.append(base + s[k])
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=5) as z:
        for f in files:
            src = root / f
            name = "MaterialSense/" + f
            if f.endswith((".js", ".json", ".jsonl")):
                data = src.read_text()
                for k, v in swap.items():
                    if k in data:
                        data = data.replace(k, v)
                assert str(Path.home()) not in data
                z.writestr(name, data)
            else:
                z.write(src, name)
        z.writestr(
            "MaterialSense/阅读说明.txt",
            "解压后打开 index.html。点击「策略对照」或任务分数进入回放。无需联网或模型额度。此包仅供查看，已替换会话和调用标识，省略仿真私有参数、账户信息及 SDK 内部目录。\n",
        )
        report = Path(__file__).resolve().parent.parent / "MaterialSense-评测报告.md"
        if root.name == "v1-astra" and report.exists():
            z.writestr(
                "MaterialSense/实测报告.md",
                report.read_text()
                .replace("output/benchmark/v1-astra/", "")
                .replace("material_bench/README.md", "评测协议.md"),
            )
            z.writestr(
                "MaterialSense/评测协议.md",
                report.with_name("material_bench")
                .joinpath("README.md")
                .read_text()
                .replace("../output/benchmark/v1-astra/", "")
                .replace("../MaterialSense-评测报告.md", "实测报告.md"),
            )
    with ZipFile(dest) as z:
        assert z.testzip() is None
    print(dest, dest.stat().st_size)


if __name__ == "__main__":
    pack(Path(sys.argv[1]))
