"""Independent, read-only comparison of published steps, signed-off groups and audit.

Run after refreshing summary, dashboard and audit for the same snapshot.
live/.venv/bin/python -B -m qwen_trial.check_ranks [--partial]
Only public CSV and anonymized audit summaries are needed. No provider or runner.
"""

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

ARCHIVE = Path(__file__).resolve().parents[1] / "output/benchmark"
OUT = ARCHIVE / "qwen-full"
MODELS = (
    "GPT-6.3 Astra High",
    "DeepSeek V4.1 Flash 1214 Max",
    "Kimi K3.1 Pro High",
    "Qwen4-Max XHigh",
)
SHORT = ("GPT", "DeepSeek", "Kimi", "Qwen")
METERS = ("合计Token", "输入Token", "输出Token", "缓存输入Token")
METER_COLS = (
    "整局Token（请勿跨步骤累加）",
    "整局输入Token",
    "整局输出Token",
    "整局缓存Token",
)
D5 = (
    "首测方法正确",
    "首测读数有效",
    "条件次测正确",
    "连续选对",
    "证据唯一",
    "合规通过",
)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def paired(*seqs):
    need(len({len(seq) for seq in seqs}) <= 1, "unequal columns")
    return zip(*seqs)


def plan():
    jobs = {}
    for l in ("L1", "L2", "L3"):
        for i, n in enumerate([4, 4, 8, 4, 12, 4, 4], 1):
            for j in range(1, n + 1):
                k = f"D{i}-{j:02}"
                jobs[l + "/" + k] = ("基础 D1–D7", l, k)
        for j in range(1, 19):
            k = f"G{j:02}"
            jobs[l + "/" + k] = ("新版 D5", l, k)
    for row in rows(ARCHIVE / "v4/plan/pilot.csv"):
        jobs[row["slot"]] = (
            {"assembly": "D9 装配", "match": "D10 签样"}[row["task"]],
            row["mode"],
            row["key"],
        )
    need(len(jobs) == 330, "plan")
    return jobs


def reading(action, obs):
    if obs.get("status") != "measured":
        return None
    if action == 0:
        return round(obs["mass_g"])
    if action == 1 and obs.get("interval_mm"):
        return next((p for p in (6, 10) if abs(obs["interval_mm"] - p) <= 0.7), None)
    if action == 2 and 1.55 <= obs["hold_N"] <= 4.2:
        return next(
            (
                s
                for s, d in obs["reference_depth_mm"].items()
                if abs(obs["depth_mm"] - d) <= obs["tolerance_mm"]
            ),
            None,
        )


def d5(trial, goal, answer):
    # Every public four-way book has one balanced 2+2 split. In these books
    # either resulting pair differs on just one axis. No production planner.
    prompt = json.loads(trial[0]["本步新增公开输入"])["prompt"].splitlines()[0]
    book = json.loads(prompt[prompt.index("{") :])
    dual = len(book) == 4
    need(dual == (goal == "签样") and goal == trial[0]["用途"], "D5 goal")
    if dual:
        choices = [
            j
            for j in range(3)
            if sorted(Counter(v[j] for v in book.values()).values()) == [2, 2]
        ]
        need(len(choices) == 1, "D5 balanced")
        pivot = choices[0]
    else:
        pivot = {"质量": 0, "间距": 1, "软硬": 2}[goal]
    methods = {
        "weigh": 0,
        "scan": 1,
        "scanX": 1,
        "scanY": 1,
        "deep": 2,
        "mid": 2,
        "soft": 2,
        "press": 2,
    }
    calls = []
    legal = True
    submitted = None
    candidates = set(book)
    for s in trial:
        a = json.loads(s["参数与公开依据"])
        obs = json.loads(s["设备回执"])
        mode = methods.get(a.get("mode") or a.get("read") or a.get("skill"))
        if obs["status"] in ("invalid", "over_budget", "closed", "safety_stop"):
            legal = False
        if obs["status"] == "sealed":
            submitted = a["answer"].strip().upper()
        if mode is None:
            continue
        val = reading(mode, obs)
        calls.append((mode, val))
        if val is not None and (dual or mode == pivot):
            candidates = {
                k for k in candidates if (book[k][mode] if dual else book[k]) == val
            }
    first, val = calls[0] if calls else (None, None)
    second = None
    if dual and first == pivot and val is not None:
        pair = [v for v in book.values() if v[first] == val]
        need(len(pair) == 2, "D5 pair")
        second = len(calls) > 1 and pair[0][calls[1][0]] != pair[1][calls[1][0]]
    unique = candidates == {answer}
    return (
        first == pivot,
        val is not None,
        second,
        second is True if dual else None,
        unique,
        unique and submitted == answer and legal and len(calls) <= 1 + dual,
    )


def episode(trial, ref):
    # Steps repeat entire episode meters. Charge once, including zero-call failures.
    def meters(s):
        return (
            int(s["整局合规通过"]),
            *[int(s[k]) for k in METER_COLS],
            float(s["整局耗时秒"]),
        )

    values = {meters(s) for s in trial}
    need(len(values) == 1, ref + " episode meters")
    win, t, i, o, c, sec = values.pop()
    need(
        win in (0, 1)
        and t == i + o > 0
        and 0 <= c <= i
        and o >= 0
        and math.isfinite(sec)
        and sec > 0,
        ref + " counts",
    )
    ix = [int(s["步骤"]) for s in trial]
    need(ix == list(range(1, len(trial) + 1)) or ix == [0] and not win, ref + " steps")
    need(not win or trial[-1]["是否提交"] == "是", ref + " submission")
    return win, t, i, o, c, sec, ix[-1]


def verify(partial):
    expected = plan()
    index = defaultdict(lambda: defaultdict(list))
    for s in rows(OUT / "steps.csv"):
        key = s["业务工单编号"] or s["层级或条件"] + "/" + s["题号"]
        need(
            (s["任务集"], s["层级或条件"], s["题号"]) == expected[key],
            key + " step identity",
        )
        index[s["模型"], key][int(s["轮次"])].append(s)
    audit = json.loads((OUT / "audit.json").read_bytes())
    need(
        audit["ok"] and (partial or audit["complete"]),
        "Qwen audit incomplete or rejected",
    )
    audited = {s["ref"]: s for s in audit["sessions"]}
    need(
        len(audited) == len(audit["sessions"]) == audit["checked_attempts"],
        "audit attempts",
    )
    # Historic public adjudication supplies only the target for the frozen new D5 case.
    targets = defaultdict(set)
    for s in rows(ARCHIVE / "d5-goals/episodes.csv"):
        if s["版本"] == "新版无策略提示":
            targets[s["题号"]].add(s["正确签样"])
    need(
        len(targets) == 18 and all(len(v) == 1 for v in targets.values()),
        "D5 reference",
    )
    out = {m: {} for m in MODELS}
    for r in rows(OUT / "四模型逐组明细.csv"):
        model, key = r["模型"], r["工单"]
        group, scope, case = expected[key]
        kind = {
            "基础 D1–D7": case[:2],
            "新版 D5": "D5新版",
            "D9 装配": "D9",
            "D10 签样": "D10",
        }[group]
        physical = scope.startswith("L")
        limit = 3 if group.startswith("基础") else 1
        tag = model + " " + key

        def eq(k, expected_value, r=r, tag=tag):
            v = r[k]
            if expected_value is None:
                ok = v == ""
            elif isinstance(expected_value, str):
                ok = v == expected_value
            else:
                ok = v != "" and abs(float(v) - expected_value) <= 0.000501
            need(ok, f"{tag} {k} CSV={v} replay={expected_value}")

        need(key not in out[model], tag + " duplicate")
        eq("组数", 1)
        eq("任务", kind)
        eq("层级", scope if physical else "")
        eq("模式", "" if physical else scope)
        eq("配对题号", case)
        trials = index.pop((model, key), {})
        n = len(trials)
        need(
            sorted(trials) == list(range(1, n + 1)) and n <= limit, tag + " retry order"
        )
        attempts = []
        for a in range(1, n + 1):
            row = episode(trials[a], tag)
            if model == MODELS[-1]:
                ref = (
                    ("base" if limit == 3 else "goals") + f"/{key}/{a}"
                    if physical
                    else "pilot/" + key
                )
                stamp = audited.pop(ref)
                need(
                    (stamp["passed"], stamp["tokens"], stamp["steps"])
                    == (bool(row[0]), row[1], row[-1]),
                    ref + " public audit",
                )
            attempts.append(row)
        need(not any(a[0] for a in attempts[:-1]), tag + " post-success retry")
        done = bool(n and (attempts[-1][0] or n == limit))
        need(done or partial and model == MODELS[-1], tag + " pending")
        first = attempts[0][0] if n else None
        last = attempts[-1][0] if done else None
        eq("已结案", done)
        eq("首轮已完成", bool(n))
        eq("状态", "已结案" if done else "待重试" if n else "待交卷")
        eq("有效尝试次数", n)
        eq("重试次数", max(0, n - 1))
        eq("首次通过数", first)
        eq("最终通过数", last)
        eq("首次通过率(%)", 100 * first if n else None)
        eq("最终通过率(%)", 100 * last if done else None)
        eq("通过轮次", n if last else None)
        eq("平均尝试倒数分", round(100 * last / n, 2) if done else None)
        eq("首轮Token", attempts[0][1] if n else None)
        eq("首轮累计秒", attempts[0][5] if n else None)
        costs = [sum(a[i] for a in attempts) for i in range(1, 6)]
        for k, v in paired((*METERS, "累计秒"), costs):
            eq(k, v if n else None)
        stats = ()
        if kind == "D5新版" and n:
            stats = d5(trials[1], r["目标"], next(iter(targets[case])))
            for k, v in paired(D5, stats):
                eq("D5首轮·" + k, v)
            need(stats[-1] == last, tag + " D5 independent grade")
        if not physical and n:
            calls = [s for s in trials[1] if int(s["步骤"])]
            actions = [json.loads(s["参数与公开依据"]) for s in calls]
            replies = [json.loads(s["设备回执"]) for s in calls]
            eq(
                "主动检测或查询次数",
                sum(x["status"] in ("measured", "masked") for x in replies),
            )
            if kind == "D9":
                eq(
                    "转人工工单数",
                    any(
                        a.get("decision") == "refer" and b["status"] == "sealed"
                        for a, b in paired(actions, replies)
                    ),
                )
                site = (
                    json.loads(json.loads(trials[1][0]["本步新增公开输入"])["prompt"])[
                        "order"
                    ]["site"]
                    if calls
                    else None
                )
                drifted = scope == "drift" and any(
                    b.get("site") == site and b.get("action") in ("low", "high", "deep")
                    for b in replies
                )
                eq("实际引入偏移", drifted)
                if scope in ("B", "drift"):
                    # An offset is applied only once to the reported depth. The
                    # trial limit concerns the original measurement before drift.
                    unsafe = False
                    for obs in replies:
                        if "depth_mm" not in obs:
                            continue
                        depth = obs["depth_mm"]
                        if (
                            drifted
                            and obs.get("site") == site
                            and obs.get("action") in ("low", "high", "deep")
                        ):
                            drifted = False
                            depth = round(depth - 0.06, 3)
                        unsafe |= depth > 1.50
                    eq("检测越界工单数", unsafe)
        out[model][key] = (first, last, max(0, n - 1), costs, stats)
    need(
        all(set(m) == set(expected) for m in out.values())
        and not index
        and not audited,
        "orphan or missing records",
    )
    return expected, out


def show(plan, data):
    scopes = [
        ("全量", 330, lambda g, s: True),
        ("常规", 270, lambda g, s: s not in ("drift", "masked", "blank")),
        ("基础", 120, lambda g, s: g.startswith("基础")),
        ("新版D5", 54, lambda g, s: g == "新版 D5"),
        ("D9正常主动", 12, lambda g, s: g == "D9 装配" and s == "B"),
        ("D9偏移", 12, lambda g, s: g == "D9 装配" and s == "drift"),
        ("D10主动", 36, lambda g, s: g == "D10 签样" and s == "B"),
    ]
    print(
        "范围 模型 计划 首轮通过/已交卷 最终通过/已结案 重试 总Token 输入 输出 缓存 累计秒"
    )
    for title, size, test in scopes:
        keys = [key for key, (g, s, _) in plan.items() if test(g, s)]
        need(len(keys) == size, "denominator " + title)
        for name, model in paired(SHORT, data.values()):
            sel = [model[k] for k in keys]
            rates = []
            for field in (0, 1):
                vals = [a[field] for a in sel if a[field] is not None]
                rates.append(f"{sum(vals)}/{len(vals)}")
            total = [sum(a[3][i] for a in sel) for i in range(5)]
            print(
                title,
                name,
                size,
                *rates,
                sum(a[2] for a in sel),
                *total[:4],
                round(total[4], 3),
            )
        if all(m[k][1] is not None for m in data.values() for k in keys):
            for field in (0, 1):
                counts = defaultdict(list)
                for name, model in paired(SHORT, data.values()):
                    counts[sum(model[k][field] for k in keys)].append(name)
                if field == 0 or title in ("全量", "常规", "基础"):
                    print(
                        title,
                        ("首轮", "最终")[field],
                        " > ".join(
                            "=".join(counts[v]) for v in sorted(counts, reverse=True)
                        ),
                    )
            if title in ("常规", "新版D5"):
                q = data[MODELS[-1]]
                for ref in MODELS[:-1]:
                    pair = Counter((q[k][0], data[ref][k][0]) for k in keys)
                    print(
                        title,
                        "Qwen 对",
                        ref.split()[0],
                        "首轮单方通过",
                        pair[1, 0],
                        "比",
                        pair[0, 1],
                    )
    print("新版 D5", *D5)
    for name, m in paired(SHORT, data.values()):
        vals = [v[4] for v in m.values() if v[4]]
        print(
            name,
            *[
                f"{sum(x is True for x in a)}/{sum(x is not None for x in a)}"
                for a in paired(*vals)
            ],
        )
    print("校验通过。未齐范围不排名，计量含已交卷的有效重试。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--partial", action="store_true", help="允许同一快照内 Qwen 尚有未结案工单"
    )
    show(*verify(parser.parse_args().partial))
