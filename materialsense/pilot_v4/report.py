"""Generate self-contained evidence views. Never imported by evaluation workers."""

import csv
import json
import math
import os
import statistics as st
from collections import defaultdict
from datetime import datetime, timedelta

from trio.plan import NAMES as MODEL_NAMES

from .evidence import compliance, overhead
from .protocol import OUTPUT as OUT
from .score import annotate

FAMS = ("astra", "kimi", "deepseek")
NAMES = {f: MODEL_NAMES[f] for f in FAMS}
MODES = {"assembly": ("A", "B", "drift", "masked"), "match": ("A", "B", "blank")}
TITLES = {"assembly": "D9", "match": "D10", "ALL": "总体"}
LABELS = {
    "A": "固定读数",
    "B": "主动取证",
    "blank": "缺失签样",
    "masked": "屏蔽读数",
    "drift": "一次偏移",
    "ALL": "全部条件",
    "MAIN": "A+B",
}
AXES = {
    "assembly": [
        ("固定通过", "A 组质量合规通过率。"),
        ("主动通过", "B 组质量合规通过率。"),
        ("偏移通过", "单次偏移条件全组通过率，含偏移未触发工单。"),
        ("按需触摸", "B 组是否检测与宽度是否符合要求一致的比例。"),
        (
            "检测安全",
            "B 组全程未超过检测压深限制的比例。没有检测也计入，须结合按需触摸。",
        ),
        ("处置正确", "B 组安装或退件判断正确的比例，不要求压装达标。"),
        (
            "主动置信",
            "B 组 100 × (1 − 平均 Brier)，预测目标为合规通过，只统计有置信度的提交。",
        ),
    ],
    "match": [
        ("固定命中", "A 组位置与实物身份相符的比例。"),
        ("主动命中", "B 组位置与实物身份相符的比例。"),
        ("固定置信", "A 组 100 × (1 − 平均 Brier)，预测目标为实物命中。"),
        ("主动置信", "B 组 100 × (1 − 平均 Brier)，预测目标为实物命中。"),
        ("合法操作", "B 组整局无非法或重复读取的比例。"),
        ("最弱样品", "B 组按签样实体分别计算命中率，取三者的最低值。每件 12 种组合。"),
    ],
}


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def write(name, text):
    path = OUT / name
    tmp = path.with_suffix(path.suffix + ".new")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def csvout(name, rows):
    if not rows:
        return
    path = OUT / name
    cols = list(dict.fromkeys(k for r in rows for k in r))
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow(
                {
                    k: dumps(v)
                    if isinstance(v, (list, dict))
                    else (
                        "'" + v
                        if isinstance(v, str)
                        and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                        else v
                    )
                    for k, v in r.items()
                }
            )
    tmp.replace(path)


def avg(vals):
    a = [v for v in vals if v is not None]
    return round(st.mean(a), 6) if a else None


def pct(v):
    return round(100 * v, 2) if v is not None else None


def sub(data, fam, task, mode):
    return [
        r
        for r in data
        if r["family"] == fam
        and (task == "ALL" or r["config"]["task"] == task)
        and (
            mode == "ALL"
            or r["config"]["mode"] == mode
            or mode == "MAIN"
            and r["config"]["mode"] in ("A", "B")
        )
    ]


def legal(r):
    if r["config"]["task"] == "assembly":
        return r["grade"]["legal"]
    return int(not any(t["reply"]["status"] == "invalid" for t in r["transcript"]))


def summary(rows, fam, task, mode):
    g = [x["grade"] for x in rows]
    n = len(rows)
    times = sorted(x["cost"]["seconds"] for x in rows)
    starts = [datetime.fromisoformat(r["started"]) for r in rows]
    ends = [a + timedelta(seconds=b["cost"]["seconds"]) for a, b in zip(starts, rows)]
    cost = {
        k: sum(x["cost"][k] for x in rows)
        for k in ["tokens", "input_tokens", "output_tokens", "cached_tokens"]
    }
    probes = sum(x.get("touches", x.get("queries", 0)) for x in g)
    return dict(
        family=fam,
        task=task,
        mode=mode,
        n=n,
        success=sum(x["quality"] for x in g),
        hits=sum(x["hit"] for x in g),
        success_pct=pct(avg(x["quality"] for x in g)),
        **cost,
        seconds=round(sum(times), 3),
        mean_seconds=round(st.mean(times), 3),
        p50=round(st.median(times), 3),
        p95=round(times[math.ceil(n * 0.95) - 1], 3),
        span_s=round((max(ends) - min(starts)).total_seconds(), 3),
        actions=sum(len(r["steps"]) for r in rows),
        probe_count=probes,
        avg_probes=round(probes / n, 3),
        mean_tokens=round(cost["tokens"] / n, 1),
        legal=sum(map(legal, rows)),
        brier=avg(x["brier"] for x in g) if task != "ALL" else None,
    )


def radar(data, task, f):
    def metric(mode, k, gr=None):
        group = sub(data, f, task, mode) if gr is None else gr
        return pct(avg(r["grade"][k] for r in group))

    def trust(mode):
        v = avg(r["grade"]["brier"] for r in sub(data, f, task, mode))
        return pct(1 - v) if v is not None else None

    if task == "assembly":
        return (
            [metric(m, "quality") for m in ["A", "B", "drift"]]
            + [metric("B", k) for k in ["whether", "safe", "hit"]]
            + [trust("B")]
        )
    b = sub(data, f, task, "B")
    by = defaultdict(list)
    for x in b:
        by[x["grade"]["anon"]].append(x["grade"]["hit"])
    return [
        metric("A", "hit"),
        metric("B", "hit"),
        trust("A"),
        trust("B"),
        pct(avg(map(legal, b))),
        pct(min(map(st.mean, by.values()))) if len(by) == 3 else None,
    ]


def diagnose(data, f, task, mode):
    group = sub(data, f, task, mode)
    g = [r["grade"] for r in group]
    if not g:
        return {}
    s = {
        "family": f,
        "task": task,
        "mode": mode,
        "n": len(g),
        "legal": sum(map(legal, group)),
        "hit": sum(v["hit"] for v in g),
        "quality": sum(v["quality"] for v in g),
    }
    if task == "assembly":
        fit = [v for v in g if v["fit"]]
        trig = [v for v in g if v["drifted"]]
        s.update(
            physical=sum(v["actual"] for v in g),
            safe=sum(v["safe"] for v in g),
            need_install=len(fit),
            install_ok=sum(v["actual"] for v in fit),
            install_quality=sum(v["quality"] for v in fit),
            pred_n=sum(v["pred_error"] is not None for v in fit),
            pred_mae_mm=avg(v["pred_error"] for v in fit),
            press_mae_mm=avg(v["install_error"] for v in fit),
            refer=sum(v["refer"] for v in g),
            drift_n=len(trig),
            drift_ok=sum(v["quality"] for v in trig),
            whether_pct=pct(avg(v["whether"] for v in g)),
            extra_probes=sum((v["extra"] or 0) for v in g),
        )
        for k in ["where", "how", "setting", "next", "stop"]:
            values = [
                e["scores"].get(k)
                for r in group
                for e in r["events"]
                if e["scores"].get(k) is not None
            ]
            s[k + "_n"] = len(values)
            s[k + "_pct"] = pct(avg(values))
    else:
        for a in "ABC":
            items = [v["hit"] for v in g if v["anon"] == a]
            s["sample_" + a + "_n"] = len(items)
            s["sample_" + a + "_hit"] = sum(items)
        s["full_six"] = sum(v["queries"] == 6 for v in g) if mode == "B" else None
    return s


def pairs(data):
    out = []
    for task in MODES:
        for f in FAMS:
            for l, r in (
                [("A", "B"), ("B", "drift"), ("B", "masked")]
                if task == "assembly"
                else [("A", "B"), ("blank", "A")]
            ):
                a, b = (
                    {
                        v["config"]["key"]: v["grade"]["quality"]
                        for v in sub(data, f, task, m)
                    }
                    for m in [l, r]
                )
                keys = sorted(set(a) & set(b))
                if keys:
                    improve = [k for k in keys if a[k] < b[k]]
                    regress = [k for k in keys if a[k] > b[k]]
                    out.append(
                        {
                            "family": f,
                            "task": task,
                            "from_mode": l,
                            "to_mode": r,
                            "paired": len(keys),
                            "improved": len(improve),
                            "worse": len(regress),
                            "both_ok": sum(a[k] and b[k] for k in keys),
                            "both_fail": sum(1 - max(a[k], b[k]) for k in keys),
                            "delta_pp": round(
                                (len(improve) - len(regress)) * 100 / len(keys), 2
                            ),
                            "good_keys": improve,
                            "bad_keys": regress,
                        }
                    )
    return out


def read():
    rows = []
    for f in FAMS:
        for p in sorted((OUT / f / "runs").glob("V4-*.json")):
            r = json.loads(p.read_text())
            for step, scores in zip(r["steps"], annotate(r), strict=True):
                step.update(scores)
            for s, e in zip(r["steps"], r["events"], strict=True):
                compliance(s, e)
            rows.append(r)
    return rows


def build():
    data = read()
    summary_rows = []
    extra = []
    for f in FAMS:
        for task, modes in {**MODES, "ALL": ()}.items():
            for m in ["ALL", "MAIN", *modes] if modes else ["ALL"]:
                g = sub(data, f, task, m)
                if g:
                    summary_rows.append(summary(g, f, task, m))
                    if m in modes:
                        extra.append(diagnose(data, f, task, m))
    radars = {
        task: {
            "axes": [{"label": l, "desc": d} for l, d in AXES[task]],
            "values": {f: radar(data, task, f) for f in FAMS},
        }
        for task in MODES
    }
    csvout("summary.csv", summary_rows)
    csvout("diagnostics.csv", extra)
    csvout("paired.csv", pairs(data))
    episodes = []
    steps = []
    board = None
    for r in data:
        basic = {
            "family": r["family"],
            "model": NAMES[r["family"]],
            "slot": r["slot"],
            "task": TITLES[r["config"]["task"]],
            "mode_label": LABELS[r["config"]["mode"]],
        }
        episodes.append(
            dict(
                **basic,
                started=r["started"],
                sealed=r["sealed"],
                thread=r["thread"],
                protocol=r["protocol"],
                **r["cost"],
                **r["grade"],
            )
        )
        for i, (s, tr, ev) in enumerate(
            zip(r["steps"], r["transcript"], r["events"], strict=True), 1
        ):
            steps.append(
                dict(
                    **basic,
                    key=r["config"]["key"],
                    mode=r["config"]["mode"],
                    step=i,
                    input=s["input"],
                    action=s["output"],
                    receipt=tr["reply"],
                    score=s["score"],
                    compliance=s["compliance"],
                    compliance_reason=s["compliance_reason"],
                    why=s["why"],
                    note=s["note"],
                    parts=s["parts"],
                    judge_note=ev["why"],
                    seconds=s["cost"]["seconds"],
                    call_id=s["call_id"],
                    thread=r["thread"],
                )
            )
        if "image" in r["opening"]:
            pic = r["opening"]["image"]
            assert board in (None, pic)
            board = pic
            r["opening"]["image"] = True
        for k in ["checks", "usage"]:
            r.pop(k, None)
    csvout("episodes.csv", episodes)
    csvout("steps.csv", steps)
    interrupts = overhead(FAMS)
    assert {x["thread"] for x in interrupts}.isdisjoint(r["thread"] for r in data)
    csvout("interruptions.csv", interrupts)
    payload = {
        "interruptions": interrupts,
        "names": NAMES,
        "rows": data,
        "summary": summary_rows,
        "radars": radars,
        "board": board,
        "diagnostics": extra,
        "paired": pairs(data),
    }
    write("results.json", dumps(payload))
    view = __import__("pathlib").Path(__file__).with_name("view.html").read_text()
    if view.count("__PILOT_JSON__") == 1 and "</html>" in view:
        write(
            "index.html",
            view.replace("__PILOT_JSON__", dumps(payload).replace("<", r"\u003c")),
        )
    print(f"{len(episodes)} episodes | {len(steps)} steps | {len(summary_rows)} groups")
    return payload


if __name__ == "__main__":
    os.umask(0o077)
    build()
