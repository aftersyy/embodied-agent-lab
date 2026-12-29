"""Count independent attempts, including all failed trials, and publish offline results."""

import argparse
import csv
import json
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import mean

from levels.run import DEFAULT, TRIALS, passed
from live.match import write_json
from material_bench.spec import NAMES, PRIMARY

HERE = Path(__file__).resolve().parent
LEVELS = {"L1": "任务决策", "L2": "主动触觉探索", "L3": "连续运动控制"}
ADDITIVE = (
    "tokens",
    "input",
    "cached",
    "output",
    "seconds",
    "actions",
    "calls",
    "attempts",
    "sim_s",
)


def load(p):
    return json.loads(p.read_text())


def fmt(x):
    return round(x, 5)


def add(rows):
    return {f: fmt(sum(r[f] for r in rows)) for f in ADDITIVE}


def tally(rows):
    finished = [r for r in rows if r["done"]]
    return dict(
        **add(finished),
        n=len(finished),
        size=len(rows),
        first=sum(x["k"] == 1 for x in finished),
        eventual=sum(bool(x["k"]) for x in finished),
        rate=mean(x["rate"] for x in finished) if finished else None,
        histogram=dict(Counter(str(x["k"]) for x in finished)),
    )


def reason(g):
    if g.get("unsafe"):
        return "触发保护停机"
    if g.get("invalid"):
        return "无效或超预算调用"
    if g["submitted"] is None:
        return "未提交"
    if g["missing"]:
        return (
            "答案正确，缺少测量 " if g["correct"] else "缺少测量且答案错误 "
        ) + "/".join(g["missing"])
    if not g["correct"]:
        return "判断错误"
    return "通过"


def extract(r, p, base, k):
    g = r["grade"]
    runtime = r["runtime"]
    t = runtime.get("tokens", {})
    z = t.get("totalTokens")
    good = r["status"] == "done" and z is not None
    a = dict(
        **base,
        num=k,
        status=r["status"],
        success=passed(r) if good else None,
        submitted=g["submitted"] if g else None,
        expected=g["expected"] if g else None,
        reason=reason(g) if g else r["status"],
        attempts=1,
        seconds=r["duration"],
        started=r["started"],
        tokens=z,
        input=t.get("inputTokens"),
        cached=t.get("cachedInputTokens"),
        output=t.get("outputTokens"),
        calls=len(r["steps"]),
        actions=sum(bool(s.get("csv")) for s in r["steps"]),
        path=p,
        sim_s=0,
        spent=g.get("spent") if g else None,
    )
    if good:
        assert t["totalTokens"] == t["inputTokens"] + t["outputTokens"]
        if base["level"] == "L1":
            a["sim_s"] = round(
                sum(
                    (4.26 if s["tool"] == "press" else 5.06)
                    for s in r["steps"]
                    if s.get("csv")
                ),
                3,
            )
        else:
            a["sim_s"] = max(
                [0] + [s["reply"].get("state", {}).get("sim_s", 0) for s in r["steps"]]
            )
    return a


def build(root=DEFAULT, show=False):
    refs = load(root / "private.json")["trials"]
    allcases = []
    details = {}
    attempts = []
    for level in LEVELS:
        for key, m in refs.items():
            c = m["case"]
            base = dict(
                level=level,
                case=key,
                family=c["family"],
                name=NAMES[c["family"]],
                block=c["block"],
            )
            hist = []
            for k in range(1, TRIALS + 1):
                p = f"{level}/{key}/{k}"
                f = root / p / "trace.json"
                if not f.exists():
                    break
                r = load(f)
                a = extract(r, p, base, k)
                hist.append(a)
                attempts.append(a)
                for s in r["steps"]:
                    s.pop("series", None)
                details[p] = dict(
                    steps=r["steps"],
                    config=r["config"],
                    message=r["message"],
                    runtime=r["runtime"],
                    grade=r["grade"],
                )
            ok = next((a["num"] for a in hist if a["success"]), 0)
            complete = [a for a in hist if a["success"] is not None]
            done = bool(ok or len(complete) == TRIALS)
            allcases.append(
                dict(
                    **base,
                    **add(complete),
                    task=c["task"],
                    done=done,
                    k=ok if done else None,
                    rate=(100 / ok if ok else 0) if done else None,
                    history=hist,
                )
            )
    groups = []
    totals = []
    for level in LEVELS:
        rows = [r for r in allcases if r["level"] == level]
        totals.append(dict(level=level, **tally(rows)))
        for f in PRIMARY:
            groups.append(
                dict(
                    level=level,
                    family=f,
                    name=NAMES[f],
                    **tally([r for r in rows if r["family"] == f]),
                )
            )
    summary = dict(
        model="gpt-6.3-astra",
        effort="high",
        levels=LEVELS,
        axes=list(PRIMARY),
        names=NAMES,
        n=sum(r["done"] for r in allcases),
        size=len(allcases),
        totals=totals,
        groups=groups,
        updated=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    audit = root / "audit.json"
    if audit.exists():
        summary["audit"] = load(audit)
    write_json(root / "summary.json", summary)
    write_json(root / "cases.json", allcases)
    save_tables(root, totals, groups, allcases, attempts)
    obj = dict(**summary, rows=allcases, details=details)
    tmp = root / "result.new"
    tmp.write_text(
        "window.displayData("
        + json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        + ");\n"
    )
    tmp.replace(root / "results.js")
    html = HERE / "dashboard.html"
    if html.exists():
        (root / "index.html").write_text(html.read_text())
    if show:
        print(json.dumps(totals, ensure_ascii=False, indent=1))
    return summary


LABEL = {
    "level": "层级",
    "name": "任务",
    "case": "题号",
    "num": "尝试序号",
    "rate": "折算成功率(%)",
    "n": "已结题数",
    "size": "总题数",
    "first": "首试通过题数",
    "eventual": "最终通过题数",
    "attempts": "尝试次数",
    "k": "首次成功序号(0为未通过)",
    "tokens": "总Token",
    "input": "输入Token",
    "cached": "其中缓存输入Token",
    "output": "输出Token",
    "seconds": "累计秒",
    "calls": "工具调用",
    "actions": "动作调用",
    "sim_s": "仿真秒",
    "status": "完成状态",
    "reason": "结果",
    "submitted": "提交",
    "expected": "参考",
    "success": "是否通过",
    "spent": "测量点数",
    "started": "启动时间",
    "path": "相对路径",
}


def export(root, file, rows, names):
    dest = root / file
    temp = dest.with_suffix(".part")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([LABEL[k] for k in names])
        for r in rows:

            def val(k):
                x = r.get(k)
                return round(x, 6) if x is not None and k == "rate" else x

            w.writerow([val(k) for k in names])
    temp.replace(dest)


def save_tables(root, totals, groups, cases, attempts):
    a = [
        "rate",
        "n",
        "size",
        "first",
        "eventual",
        "attempts",
        "tokens",
        "input",
        "cached",
        "output",
        "seconds",
        "sim_s",
        "actions",
        "calls",
    ]
    export(root, "levels.csv", totals, ["level"] + a)
    export(root, "tasks.csv", groups, ["level", "name"] + a)
    export(
        root,
        "questions.csv",
        cases,
        ["level", "name", "case", "rate", "k", "attempts"] + a[6:],
    )
    export(
        root,
        "attempts.csv",
        attempts,
        [
            "level",
            "name",
            "case",
            "num",
            "success",
            "reason",
            "submitted",
            "expected",
            "spent",
            *a[6:],
            "started",
            "path",
        ],
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=DEFAULT)
    ap.add_argument("--watch", action="store_true")
    a = ap.parse_args()
    last = None
    while True:
        stats = [
            p.stat().st_mtime_ns
            for p in [
                *a.root.glob("L*/*/*/trace.json"),
                HERE / "dashboard.html",
                a.root / "audit.json",
            ]
            if p.exists()
        ]
        if last != stats:
            last = stats
            summary = build(a.root, not a.watch)
            if summary["n"] == summary["size"]:
                break
        if not a.watch:
            break
        time.sleep(1.4)
