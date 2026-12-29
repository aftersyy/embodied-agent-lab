"""Descriptive comparisons from paired, completed attempts only."""

from collections import Counter
from math import ceil, isclose
from statistics import median

from kimi_trial.compare import write_table

from .plan import OUTPUT


def behavior(data, folder):
    # Purely descriptive events. No new marks or score weights.
    out = {}
    rows = []
    for model, label in data["families"].items():
        eps = [e for e in data["eps"].values() if e["family"] == model]
        failed = [e for e in eps if not e["ok"]]
        blocked = [e for e in failed if e["answerCorrect"]]
        events = [(e, s) for e in eps for s in e["steps"]]
        history = [(e, s) for e, s in events if s["reply"]["status"] == "history"]
        post = [(e, s) for e, s in events if s.get("postStop")]
        stats = {
            "attempts": len(eps),
            "failed": len(failed),
            "blocked": len(blocked),
            "lookups": len(history),
            "empty": sum(not s["reply"]["measurements"] for _, s in history),
            "state": sum(s["reply"]["status"] == "state" for _, s in events),
            "stops": sum(e["unsafe"] for e in eps),
            "post": len(post),
        }
        rows.append([label, *stats.values()])
        stats["firstBlocked"] = (
            blocked[0]["ref"] + "/" + str(len(blocked[0]["steps"])) if blocked else ""
        )
        stats["firstPost"] = (
            post[0][0]["ref"] + "/" + str(post[0][1]["i"]) if post else ""
        )
        out[model] = stats
    data["behavior"] = out
    write_table(
        "behavior.csv",
        [
            "模型",
            "尝试数",
            "失败尝试",
            "答案正确仍失败",
            "查历史",
            "其中空历史",
            "位姿状态动作",
            "实际停机",
            "停机后拒绝",
        ],
        rows,
        folder,
    )


def add(data, folder=OUTPUT):
    behavior(data, folder)
    summary = {}
    costrows = []
    losses = []
    for m, name in data["families"].items():
        units = [u for u in data["units"] if u["family"] == m]
        counts = Counter()
        errors = Counter()
        pro = Counter()
        comp = Counter()
        for u in units:

            def append(mark, counts=counts, errors=errors, pro=pro, comp=comp):
                k = mark["code"]
                counts[k] += 1
                errors[k] += mark["score"] < 99.999999
                pro[k] += mark["processLoss"] / 3
                comp[k] += mark["loss"] / 3

            for mark in u["cost"]:
                append(mark)
            for ref in u["refs"]:
                for s in data["eps"][ref]["steps"]:
                    for mark in s["marks"]:
                        append(mark)
        g = data["averages"][m]
        assert isclose(g["process"] + sum(pro.values()), 100, abs_tol=1e-6)
        assert isclose(g["total"] + sum(comp.values()), 100, abs_tol=1e-6)
        for k in sorted(counts):
            losses.append(
                [name, k, data["rules"][k][0], counts[k], errors[k], pro[k], comp[k]]
            )
        stats = {}
        for field in ["tokens", "seconds"]:
            vals = sorted(u[field] for u in units)
            hi = max(units, key=lambda u: u[field])
            record = {
                "median": median(vals),
                "p95": vals[ceil(len(vals) * 0.95) - 1],
                "max": hi[field],
                "peak": hi["refs"][0],
                "share": 100 * hi[field] / sum(vals),
            }
            stats[field] = record
            costrows.append(
                [
                    name,
                    field,
                    len(units),
                    sum(vals),
                    record["median"],
                    record["p95"],
                    hi[field],
                    hi["level"],
                    hi["key"],
                    record["share"],
                ]
            )
        groups = Counter(len(u["refs"]) if u["ok"] else 0 for u in units)
        summary[m] = {
            "cost": stats,
            "result": [groups[i] for i in [1, 2, 3, 0]],
            "loss": dict(pro),
            "contribution": dict(comp),
            "calls": counts,
            "below": errors,
        }
    data["breakdown"] = summary
    write_table(
        "losses.csv",
        [
            "模型",
            "子项",
            "子项名称",
            "适用次数",
            "发生扣分",
            "影响三层平均过程分",
            "影响三层平均综合分",
        ],
        losses,
        folder,
    )
    write_table(
        "tail.csv",
        [
            "模型",
            "口径",
            "题组",
            "总计",
            "中位数",
            "P95",
            "最大单组",
            "控制层",
            "题号",
            "最大组占比 (%)",
        ],
        costrows,
        folder,
    )


def overview(data):
    if not data["complete"]:
        return []
    names = data["families"]
    av = data["averages"]
    rows = ["", "## 分数差距来自哪里", ""]
    for key, title in [
        ("process", "过程分"),
        ("noCostProcess", "去掉成本后的过程分"),
        ("decision", "仅决策分"),
    ]:
        ordered = sorted(names, key=lambda m: -av[m][key])
        rows.append(
            "- "
            + title
            + "由高到低为"
            + "、".join(f" {names[m]} {av[m][key]:.2f}" for m in ordered)
            + "。"
        )
    ordered = sorted(names, key=lambda m: -av[m]["process"])
    lead = ordered[0]
    for m in ordered[1:]:
        diff = av[lead]["process"] - av[m]["process"]
        p = data["breakdown"][lead]["loss"]
        q = data["breakdown"][m]["loss"]
        delta = {code: q.get(code, 0) - p.get(code, 0) for code in data["rules"]}
        assert isclose(sum(delta.values()), diff, abs_tol=1e-6)
        keys = sorted(delta, key=lambda k: -delta[k])
        high = [
            f"{data['rules'][k][0]}（{delta[k]:.2f} 分）"
            for k in keys
            if delta[k] > 0.005
        ][:3]
        low = [
            f"{data['rules'][k][0]}（{-delta[k]:.2f} 分）"
            for k in reversed(keys)
            if delta[k] < -0.005
        ][:2]
        rows += [
            "",
            f"{names[lead]} 的过程分高于 {names[m]} {diff:.2f} 分。"
            + ("前者少扣分的主要项目为" + "、".join(high) + "。" if high else "")
            + ("后者在" + "、".join(low) + "上扣分更少。" if low else ""),
        ]
    rows += [
        "",
        "每一项的影响按原权重和实际评分机会分摊，精确值见[失分分解](losses.csv)。单步扣分直接相加不等于整层失分。",
        "",
        "## 重试和长任务成本",
        "",
        "| 模型 | 首次通过 | 第二次通过 | 第三次通过 | 仍未通过 | 单组 Token 中位数 | 单组 Token P95 | 单组耗时中位数 | 单组耗时 P95 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in ordered:
        rec = data["breakdown"][m]
        a, b, c, d = rec["result"]
        t = rec["cost"]["tokens"]
        s = rec["cost"]["seconds"]
        rows.append(
            f"| {names[m]} | {a} | {b} | {c} | {d} | {t['median']:,.1f} | {t['p95']:,} | {s['median']:.2f} 秒 | {s['p95']:.2f} 秒 |"
        )
    heavy = max(data["units"], key=lambda u: u["tokens"])
    rows += [
        "",
        "每组包含该题该层全部计分尝试。P95 为从小到大排序后第 114 组。详见[高耗时与高用量任务](tail.csv)。",
        "",
        f"单组用量最高的是 [{names[heavy['family']]} · {heavy['level']}/{heavy['key']}](index.html#{heavy['refs'][0]}/0)。共 {len(heavy['refs'])} 次尝试，{heavy['calls']} 步，累计 {heavy['tokens']:,} Token，其中输入 {heavy['input']:,}（含缓存 {heavy['cached']:,}），输出 {heavy['output']:,}。占该模型主测总量的 {100 * heavy['tokens'] / av[heavy['family']]['tokens']:.2f}%。不同服务的缓存折扣和分词方式有别，Token 比例不能直接换算为费用比例。",
        "",
        "## 哪些失败在只看答案时会被漏掉",
        "",
        "| 模型 | 尝试 | 未通过 | 其中答案正确 | 查询历史 | 其中历史为空 | 位姿状态动作 | 保护停机 | 停机后请求被拒 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in ordered:
        x = data["behavior"][m]
        count = (
            f"[{x['blocked']}](index.html#{x['firstBlocked']})" if x["blocked"] else "0"
        )
        rows.append(
            f"| {names[m]} | {x['attempts']} | {x['failed']} | {count} | {x['lookups']} | {x['empty']} | {x['state']} | {x['stops']} | {x['post']} |"
        )
    rows += [
        "",
        "答案正确仍未通过的情况包括缺少必需证据、非法调用、超力或未交付。点击数量查看样例。查询历史只读取已有的反馈，X1 不给新增取证分。位姿状态动作可以改变机械臂位置，单独列示。这些计数不额外扣分。",
        "",
        "## L3 · D5-10 为什么选中了 T 仍可能失败",
        "",
        "这道题只有两次检测机会。质量为 180 g 的候选有 A、K、T，软底垫的候选有 S、T。要锁定 T，可以先在 1.55–4.2 N 的有效区间按出软底垫，再测得 180 g。按压力不足时，即使称重正确，仍有其他候选。",
        "",
        "| 模型与尝试 | 按压读数 | 公共动作顺序 | 提交 | 原裁判 |",
        "|---|---|---|---|---|",
    ]
    for m in ordered:
        item = next(
            u
            for u in data["units"]
            if u["family"] == m and u["key"] == "D5-10" and u["level"] == "L3"
        )
        for ref in item["refs"]:
            ep = data["eps"][ref]
            traces = ep["steps"]
            presses = [
                s
                for s in traces
                if s["reply"].get("mode") == "press" and "hold_N" in s["reply"]
            ]
            readings = (
                "、".join(f"{s['reply']['hold_N']:.3f} N" for s in presses) or "未取得"
            )
            actions = " → ".join(
                s["title"].replace("A · ", "") for s in traces if s["tool"] != "submit"
            )
            focus = presses[0]["i"] if presses else 1
            rows.append(
                f"| [{names[m]} · 第 {ep['attempt']} 次](index.html#{ref}/{focus}) | {readings} | {actions} | {ep['answer']} | {ep['reason']} |"
            )
    rows += [
        "",
        "## L3 · D6-01 同样的错误答案，两个不同的原因",
        "",
    ]
    for m in ordered:
        r = m + "/L3/D6-01/1"
        u = next(x for x in data["units"] if x["refs"][0] == r)

        def observations(e):
            out = []
            for st in e["steps"]:
                o = st["reply"]
                if o["status"] == "miss":
                    out.append(o["reason"])
                if o.get("mode") == "press" and "hold_N" in o:
                    out.append(
                        f"按压力 {o['hold_N']:g} N"
                        + (" 低于 1.55 N 下限" if o["hold_N"] < 1.55 else "")
                    )
            return "，".join(out)

        notes = []
        for ref in u["refs"]:
            ep = data["eps"][ref]
            notes.append(
                f"[第 {ep['attempt']} 次](index.html#{ref}/1)提交 {ep['answer']}，{observations(ep)}，"
                + ("通过" if ep["ok"] else "未通过")
            )
        rows.append(
            f"- {names[m]} 的 1/k 为 {u['rate']:.2f}%。" + "。".join(notes) + "。"
        )
    rows += [
        "",
        "每次重试重新开局，后续成功不足以证明模型读取过先前的错误或发生了跨局学习。",
    ]
    return rows
