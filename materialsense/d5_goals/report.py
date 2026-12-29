"""Post-run export only. Never passed to an inference worker."""

import csv
import hashlib
import json
import os
import shutil
import statistics
from collections import defaultdict
from pathlib import Path

from materials_v2.spec import make
from trio.plan import NAMES, ROOT

from . import bank
from .analysis import FAMILIES, LEVELS, cohort, collect

HERE = Path(__file__).parent
OUT = ROOT / "output/benchmark/d5-goals"
SHORT = {"astra": "GPT", "kimi": "Kimi", "deepseek": "DeepSeek"}
METRICS = {
    "first_method_ok": "首测方法正确",
    "first_reading_valid": "首测读数有效",
    "second_method_ok": "条件次测正确",
    "first_and_second_ok": "两步方法均正确",
    "evidence_unique": "证据唯一",
    "passed": "合规通过",
}
LEVEL_NAMES = {"L1": "技能选择", "L2": "参数设定", "L3": "分段运动"}
V = {"old": "旧版有提示", "new": "新版无策略提示"}


def js(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def safe(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (list, dict)):
        return js(v)
    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + v
    return v


def write(path, head, rows):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows([safe(x) for x in row] for row in rows)
    os.replace(tmp, path)


def ratio(x, k):
    return (sum(bool(r[k]) for r in x), sum(r[k] is not None for r in x))


def count(x, k="passed"):
    a, b = ratio(x, k)
    return f"{a}/{b}" if b else "—"


def rate(x, k="passed"):
    a, b = ratio(x, k)
    return 100 * a / b if b else None


def pp(x, k="passed"):
    v = rate(x, k)
    return f"{v:.1f}%" if v is not None else "—"


def resource(x, k):
    return sum(r[k] for r in x)


def avg(x, k):
    return (resource(x, k) / len(x)) if x else None


def sub(rows, f=None, v="new", b=None, l=None, g=None):
    return [
        r
        for r in rows
        if (not f or r["family"] == f)
        and r["variant"] == v
        and (not b or r["budget"] == b)
        and (not l or r["level"] == l)
        and (not g or r["goal"] == g)
    ]


def branches(rows):
    grouped = defaultdict(list)
    for r in rows:
        if r["budget"] == 2:
            grouped[r["level"], r["first_expected"]].append(r)
    total = 0
    wins = 0
    eligible = 0
    for group in grouped.values():
        if len(group) != 4:
            continue
        total += 1
        if all(r["second_method_ok"] is not None for r in group):
            eligible += 1
            assert len({r["second_expected"] for r in group}) == 2
        wins += int(all(r["first_and_second_ok"] for r in group))
    return wins, eligible, total


def attach(rows):
    dest = OUT / "media"
    dest.mkdir(exist_ok=True)

    def copy(file):
        if not file:
            return None
        p = Path(file)
        assert p.is_file() and p.suffix in (".jpg", ".mp4")
        target = dest / (hashlib.sha256(p.read_bytes()).hexdigest()[:24] + p.suffix)
        if not target.exists():
            shutil.copyfile(p, target)
        return target.relative_to(OUT).as_posix()

    for r in rows:
        r["board"] = copy(r["board"])
        assert r["board"]
        for s in r["steps"]:
            for k in ("image", "video"):
                s[k] = copy(s[k])
    return rows


def export(rows):
    labels = ["版本", "模型", "层级", "题号", "检测预算", "目标"]
    items = []
    steps = []
    with (OUT / "events.jsonl").open("w", encoding="utf-8") as jf:
        for r in rows:
            key = [
                V[r["variant"]],
                NAMES[r["family"]],
                r["level"],
                r["case"],
                r["budget"],
                r["goal"],
            ]
            details = [
                r[q]
                for q in (
                    "first_expected",
                    "first_action",
                    "second_expected",
                    "second_action",
                    *METRICS,
                    "answer",
                    "expected",
                    "reason",
                    "tokens",
                    "input_tokens",
                    "output_tokens",
                    "cached_tokens",
                    "seconds",
                )
            ]
            items.append(key + details + [len(r["steps"]), r["prompt"], r["board"]])
            prev = {
                "base": r["base"],
                "developer": r["developer"],
                "tools": r["tools"],
                "prompt": r["prompt"],
                "image": r["board"],
            }
            for i, s in enumerate(r["steps"], 1):
                args = s["args"]
                steps.append(
                    key
                    + [
                        i,
                        prev,
                        s["tool"],
                        args.get("intent"),
                        args.get("basis"),
                        {k: v for k, v in args.items() if k not in ("intent", "basis")},
                        s["reply"],
                        s["image"],
                        s["video"],
                        s["seconds"],
                        s["score"],
                        100 - s["score"] if s["score"] is not None else None,
                        s["why"],
                    ]
                )
                prev = {"reply": s["reply"], "image": s["image"]}
            jf.write(js(r) + "\n")
    write(
        OUT / "episodes.csv",
        labels
        + [
            "保证可解的首测",
            "实际首测",
            "应选次测（有条件）",
            "实际次测",
            *METRICS.values(),
            "提交",
            "正确签样",
            "任务判定",
            "总Token",
            "输入Token",
            "输出Token",
            "缓存Token已含",
            "累计秒",
            "工具调用次数",
            "用户题面",
            "初始图像",
        ],
        items,
    )
    write(
        OUT / "steps.csv",
        labels
        + [
            "步骤",
            "本步新增输入（首步含指令及工具）",
            "工具",
            "公开目的",
            "公开依据",
            "动作参数",
            "执行反馈",
            "回执图像",
            "运动录像",
            "步间秒",
            "诊断分",
            "诊断扣分",
            "判分说明",
        ],
        steps,
    )
    h = ["版本", "模型", "层级", "任务范围", "计划组数", "有效交卷", "完成覆盖率%"]
    for name in METRICS.values():
        h += [name + "数", name + "分母", name + "率%"]
    h += [
        "总Token",
        "输入Token",
        "输出Token",
        "缓存Token已含",
        "平均Token",
        "累计秒",
        "平均秒",
        "中位秒",
        "四题均完成两次正确选择的组数",
        "具备全部次测机会的组数",
        "四题组数",
    ]
    report = []
    for f in FAMILIES:
        for l in [None, *LEVELS]:
            for v, b, g, name in [
                ("old", 2, None, "两步签样"),
                ("new", 2, None, "两步签样"),
                ("new", 1, None, "单步合计"),
                ("new", None, None, "全部新题"),
            ] + [("new", 1, t, t) for t in ["质量", "软硬", "间距"]]:
                x = sub(rows, f, v, b, l, g)
                goal = (2 if g else 6 if b == 1 else 12 if b == 2 else 18) * (
                    1 if l else 3
                )
                entry = [
                    V[v],
                    NAMES[f],
                    l or "全部",
                    name,
                    goal,
                    len(x),
                    round(100 * len(x) / goal, 3),
                ]
                for m in METRICS:
                    a, n = ratio(x, m)
                    entry.extend(
                        [a, n, round(a / n * 100, 4) if n and len(x) == goal else None]
                    )
                entry.extend(
                    [
                        resource(x, k)
                        for k in [
                            "tokens",
                            "input_tokens",
                            "output_tokens",
                            "cached_tokens",
                        ]
                    ]
                )
                entry.extend(
                    [
                        round(avg(x, "tokens"), 2) if x else None,
                        round(resource(x, "seconds"), 3),
                        round(avg(x, "seconds"), 3) if x else None,
                        round(statistics.median(r["seconds"] for r in x), 3)
                        if x
                        else None,
                    ]
                )
                report.append(entry + list(branches(x)))
    write(OUT / "summary.csv", h, report)
    cases = []
    for v, books in [("old", make()), ("new", bank())]:
        for key, c in books.items():
            if c["family"] != "D5":
                continue
            for f in FAMILIES:
                x = [
                    r
                    for r in rows
                    if r["case"] == key and r["variant"] == v and r["family"] == f
                ]
                cases.append(
                    [
                        V[v],
                        NAMES[f],
                        key,
                        c["budget"],
                        len(x),
                        sum(r["passed"] for r in x),
                        round(100 * sum(r["passed"] for r in x) / 3, 2)
                        if len(x) == 3
                        else None,
                        resource(x, "tokens"),
                        round(resource(x, "seconds"), 3),
                    ]
                    + [
                        next((int(r["passed"]) for r in x if r["level"] == l), None)
                        for l in LEVELS
                    ]
                )
    write(
        OUT / "cases.csv",
        [
            "版本",
            "模型",
            "任务",
            "预算",
            "已测层级数",
            "通过层级数",
            "层级通过率%（非独立重试）",
            "合计Token",
            "累计秒",
            "L1通过",
            "L2通过",
            "L3通过",
        ],
        cases,
    )
    return len(steps)


def dashboard(rows):
    audit = OUT / "audit.json"
    a = json.loads(audit.read_text()) if audit.exists() else {}
    data = {
        "rows": rows,
        "names": NAMES,
        "audit": {
            k: v
            for k, v in a.items()
            if k
            in (
                "status",
                "complete",
                "expected",
                "completed",
                "verified",
                "distinct_threads",
                "protocol_slots",
                "initial_boards",
                "replay",
                "totals",
            )
        },
    }
    src = (HERE / "dashboard.html").read_text()
    if "<!--D5_DATA-->" in src:
        inject = (
            "<script>window.D5="
            + js(data).replace("<", "\\u003c").replace(">", "\\u003e")
            + ";</script>"
        )
        tmp = OUT / "tmp.html"
        tmp.write_text(src.replace("<!--D5_DATA-->", inject))
        tmp.replace(OUT / "index.html")


def build():
    rows = collect(OUT)
    for f in FAMILIES:
        assert cohort(rows, f, "old")["done"] == 36
        print(f, cohort(rows, f, "new")["done"])
    attach(rows)
    n = export(rows)
    dashboard(rows)
    print("episodes", len(rows), "steps", n)
    return rows


if __name__ == "__main__":
    build()
