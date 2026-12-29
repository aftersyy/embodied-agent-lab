"""Scores the completed archives. Executed outside the model workers, without credentials."""

import math
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from statistics import mean

from kimi_trial.compare import collect, save, write_table
from materials_v2.spec import NAMES as TASK_NAMES
from process_score import score

from .audit import ORDER, SOURCES, manifest
from .billing import attach
from .breakdown import add
from .plan import CASES, LEVELS, NAMES, OUTPUT, TASKS, run
from .score_ext import episode

HERE = Path(__file__).parent
L = ["process", "total", "decision", "noLook", "noCost", "noReadback", "rate"]
C = [
    "n",
    "ok",
    "first",
    "attempts",
    "moves",
    "calls",
    "unsafe",
    "invalid",
    "tokens",
    "input",
    "output",
    "cached",
    "seconds",
    "below",
]


def aggregate(ds):
    return {
        **{k: mean(d[k] for d in ds) for k in L},
        **{k: sum(d[k] for d in ds) for k in C},
        "axes": {
            k: mean(d["axes"][k] for d in ds if k in d["axes"])
            for k in score.AXES
            if any(k in d["axes"] for d in ds)
        },
    }


def costing(units, eps):
    # Replay the earlier per-model three-level cost normalization for reference only.
    us = deepcopy(units)
    for u in us:
        u["cost"] = []
        for key, code in [("tokens", "E1"), ("seconds", "E2")]:
            v = min((z[key] for z in us if z["ok"] and z["key"] == u["key"]), default=0)
            u["cost"].append(
                score.mark(
                    code, 100 * v / u[key] if u["ok"] else 0, "单模型三层成本口径复算"
                )
            )
    return {l: score.rollup([u for u in us if u["level"] == l], eps) for l in LEVELS}


def details(data):
    eps = data["eps"]
    domains = {}
    orig = {}
    rows = []
    attempts = []
    for m, display in data["families"].items():
        units = [u for u in data["units"] if u["family"] == m]
        orig[m] = costing(units, eps)
        domains[m] = {}
        for l in LEVELS:
            us = [u for u in units if u["level"] == l]
            domains[m][l] = {}
            for d, name in TASK_NAMES.items():
                subset = [u for u in us if u["domain"] == d]
                q = score.rollup(subset, eps)
                domains[m][l][d] = q
                rows.append(
                    [
                        display,
                        l,
                        d,
                        name,
                        q["n"],
                        q["first"],
                        q["ok"],
                        q["rate"],
                        q["process"],
                        q["total"],
                        q["decision"],
                        q["tokens"],
                        q["seconds"],
                        q["attempts"],
                        q["unsafe"],
                        q["invalid"],
                    ]
                )
            for u in us:
                for ref in u["refs"]:
                    e = eps[ref]
                    attempts.append(
                        [
                            display,
                            l,
                            u["key"],
                            e["attempt"],
                            e["ok"],
                            e["reason"],
                            e["answer"],
                            e["expected"],
                            e["tokens"],
                            e["input"],
                            e["cached"],
                            e["output"],
                            e["seconds"],
                            len(e["steps"]),
                            e["unsafe"],
                            e["invalid"],
                        ]
                    )
            q = data["score"][m][l]
            q["noCostProcess"] = sum(
                score.AXES[k][1] * v for k, v in q["axes"].items() if k not in "ER"
            ) / sum(score.AXES[k][1] for k in q["axes"] if k not in "ER")
            q["originalProcess"] = orig[m][l]["process"]
            q["originalTotal"] = orig[m][l]["total"]
            q["macroRate"] = mean(v["rate"] for v in domains[m][l].values())
            if m == "astra":
                base = next(
                    r
                    for r in score.records(score.DEST / "summary.csv")
                    if r["题组"] == "main" and r["控制层"] == l
                )
                assert all(
                    abs(orig[m][l][x] - float(base[y])) < 1e-6
                    for x, y in [
                        ("process", "过程分"),
                        ("total", "综合分"),
                        ("decision", "决策分"),
                        ("tokens", "Token累计"),
                        ("seconds", "累计秒"),
                    ]
                )
    headers = [
        "模型",
        "控制层",
        "任务类",
        "名称",
        "题数",
        "首过",
        "最终通过",
        "逐题 1/k (%)",
        "过程分",
        "综合分",
        "决策分",
        "总 Token",
        "累计秒",
        "尝试",
        "停机",
        "无效调用",
    ]
    write_table("domains.csv", headers, rows, OUTPUT)
    write_table(
        "attempts.csv",
        [
            "模型",
            "控制层",
            "题目",
            "尝试",
            "通过",
            "裁判原因",
            "提交",
            "目标",
            "Token",
            "输入",
            "缓存",
            "输出",
            "秒",
            "工具调用",
            "保护停机",
            "无效调用",
        ],
        attempts,
        OUTPUT,
    )
    data["domains"] = domains
    data["domainNames"] = TASK_NAMES
    data["averages"] = {}
    summary = []
    for m, display in data["families"].items():
        scores = data["score"][m]
        a = aggregate(list(scores.values()))
        a.update(
            {
                k: mean(g[k] for g in scores.values())
                for k in [
                    "noCostProcess",
                    "macroRate",
                    "originalTotal",
                    "originalProcess",
                ]
            }
        )
        data["averages"][m] = a
        for label, g in [("三层均值", a), *scores.items()]:
            summary.append(
                [
                    display,
                    label,
                    *[
                        g[k]
                        for k in [
                            "n",
                            "first",
                            "ok",
                            "attempts",
                            "rate",
                            "macroRate",
                            "process",
                            "total",
                            "decision",
                            "noCostProcess",
                            "originalProcess",
                            "originalTotal",
                            "unsafe",
                            "invalid",
                            "tokens",
                            "seconds",
                            "calls",
                        ]
                    ],
                ]
            )
    write_table(
        "overview.csv",
        [
            "模型",
            "层级",
            "组数",
            "首过",
            "最终通过",
            "尝试",
            "逐题平均 1/k (%)",
            "七类等权 1/k (%)",
            "共同成本过程分",
            "共同成本综合分",
            "仅决策分",
            "去成本过程分",
            "单模型原口径过程分",
            "单模型原口径综合分",
            "保护停机",
            "无效调用",
            "Token",
            "累计秒",
            "工具调用",
        ],
        summary,
        OUTPUT,
    )
    rules = deepcopy(score.RULES)
    for code, cost in [("E1", "Token"), ("E2", "墙钟耗时")]:
        rules[code] = [
            rules[code][0],
            "同一道题在已完成模型的三层共同结算",
            f"100 × 同题所有成功组最低累计{cost} / 本组累计{cost}。计入同组全部重试，未通过得 0。",
        ]
    rules["A1"] = list(rules["A1"])
    rules["A1"][2] += (
        "已停机情况下再次发出的运动请求没有执行，按已关闭计 0，停机本身只记一次。"
    )
    data["rules"] = rules
    write_table(
        "rules.csv",
        ["代码", "维度", "维度权重", "子项", "适用条件", "规则"],
        [[k, *score.AXES[k[0]], *v] for k, v in rules.items()],
        OUTPUT,
    )
    data["built"] = datetime.now().astimezone().isoformat(timespec="seconds")
    data["complete"] = len(data["families"]) == len(ORDER)
    return data


def build(families):
    checks = manifest(families)
    data = collect(
        CASES,
        False,
        score_attempt=episode,
        sources={k: SOURCES[k] for k in families},
        titles={k: NAMES[k] for k in families},
        names={key: TASK_NAMES[key[:2]] for key in CASES},
    )
    data["checks"] = checks
    details(data)
    attach(data)
    add(data)
    data["common"] = {"base": run.d.BASE, "developer": run.d.GUIDE}
    data["tools"] = {
        l + "/" + k: run.read(run.DEFAULT / l / k / "1/trace.json")["config"]["tools"]
        for l, k in TASKS
    }
    assert len(data["units"]) == len(families) * len(TASKS)
    assert all(
        math.isclose(
            100 - s["score"], sum(m["localLoss"] for m in s["marks"]), abs_tol=1e-6
        )
        for e in data["eps"].values()
        for s in e["steps"]
    )
    return data


def main():
    families = [f for f in ORDER if (OUTPUT / ("evidence-" + f + ".json")).exists()]
    data = build(families)
    save(data, OUTPUT, sources=SOURCES, template=HERE / "index.html")
    from .report import render

    render(data)
    print(
        {
            k: (v["process"], v["total"], v["tokens"])
            for k, v in data["averages"].items()
        }
    )


if __name__ == "__main__":
    main()
