"""Read-only diagnosis of the archived MaterialSense V2 runs. No network or model calls."""

import csv
import hashlib
import json
import math
import re
from collections import Counter
from itertools import combinations
from pathlib import Path
from statistics import mean

BENCH = Path(__file__).resolve().parents[1] / "output" / "benchmark"
SOURCE = BENCH / "trio-full" / "comparison.json"
DEST = BENCH / "v3" / "retro"
CODES = {
    "D1": r"[LW][HS]",
    "D2": r"[YN]{2}",
    "D3": r"[LW]",
    "D4": r"[A-Z]",
    "D5": r"[A-Z]",
    "D6": r"[A-Z](?:\+[A-Z])*",
    "D7": r"[0-9]+",
}
COUNTS = [
    "strict",
    "exact",
    "semantic",
    "format_bad",
    "unresolved",
    "semantic_blocked",
    "exact_blocked",
    "evidence",
    "evidence_ops",
    "history",
    "empty",
    "state",
    "invalid",
    "stops",
    "post_stop",
    "d3_n",
    "d3_wrong",
    "d3_fixed",
    "d3_preserved",
    "d7_n",
    "d7_delivered",
    "d7_clean",
    "tokens",
    "input",
    "cached",
    "output",
    "seconds",
    "steps",
]


def parse(domain, raw, prompt="", measured=None, delivered=False):
    """Target-blind closed grammar. No prefix matching, substring rescue or free text grading."""
    value = (raw or "").strip().upper()
    if re.fullmatch(CODES[domain], value) and (
        domain != "D6" or value.split("+") == sorted(set(value.split("+")))
    ):
        return value, "code"
    if domain == "D3":
        m = re.fullmatch(r"W（实测([0-9]+(?:\.[0-9]+)?)G，达到([0-9]+)G阈值）", value)
        cut = re.search(r"阈值\s*([0-9]+)g", prompt)
        if (
            m
            and cut
            and measured is not None
            and (
                float(m[1]) == measured
                and int(m[2]) == int(cut[1])
                and measured >= int(m[2])
            )
        ):
            return "W", "D3_supported_measurement"
    if domain == "D7":
        m = re.fullmatch(r"DELIVERED ([0-9]+)", value)
        if m and delivered and measured is not None and int(m[1]) == round(measured):
            return m[1], "D7_supported_delivery"
    return None, "unresolved"


def evaluate(e):
    steps, domain = e["steps"], e["domain"]
    sealed = [s for s in steps if s["reply"]["status"] == "sealed"]
    if len(sealed) != 1 or sealed[0] is not steps[-1]:
        raise ValueError(f"V2 封存协议不匹配 {e['ref']}")
    final = sealed[0]["args"]
    raw = final["answer"]
    assert raw.strip().upper() == e["answer"]
    obs = [s["reply"] for s in steps]
    measurements = [
        o["mass_g"]
        for o in obs
        if o["status"] in ("observed", "measured") and "mass_g" in o
    ]
    mass = measurements[0] if len(measurements) == 1 else None
    delivered = domain == "D7" and any(o["status"] == "delivered" for o in obs)
    decoded, rule = parse(domain, raw, e["prompt"], mass, delivered)
    semantic = decoded == e["expected"]
    exact = bool(e["answerCorrect"])
    assert exact == (e["answer"] == e["expected"])
    assert not exact or semantic
    confidence = float(final["confidence"])
    assert 0 <= confidence <= 1
    prior = next(
        (
            s["args"]["prediction"]
            for s in steps
            if s["reply"]["status"] == "prior_recorded"
        ),
        None,
    )
    d3 = domain == "D3"
    if d3:
        assert prior in ("W", "L") and steps[0]["reply"]["status"] == "prior_recorded"
    wrong = d3 and prior != e["expected"]
    diagnostic = {
        "ref": e["ref"],
        "model": e["family"],
        "level": e["level"],
        "domain": domain,
        "case": e["key"],
        "attempt": e["attempt"],
        "strict": int(e["ok"]),
        "exact": int(exact),
        "semantic": int(semantic),
        "format_bad": int(rule != "code"),
        "unresolved": int(decoded is None),
        "semantic_blocked": int(semantic and not e["ok"]),
        "exact_blocked": int(exact and not e["ok"]),
        "original_reason": e["reason"],
        "raw_submission": raw,
        "expected": e["expected"],
        "parsed": decoded,
        "parse_rule": rule,
        "prior": prior,
        "d3_n": int(d3),
        "d3_wrong": int(wrong),
        "d3_fixed": int(wrong and semantic and mass is not None),
        "d3_preserved": int(d3 and not wrong and semantic and mass is not None),
        "d7_n": int(domain == "D7"),
        "d7_delivered": int(delivered),
        "d7_clean": int(delivered and not e["unsafe"] and not e["invalid"]),
        "confidence": confidence,
        "brier": (confidence - int(semantic)) ** 2,
        "invalid": e["invalid"],
        "steps": len(steps),
        **{k: e[k] for k in ("tokens", "input", "cached", "output", "seconds")},
    }
    assert e["tokens"] == e["input"] + e["output"] and e["cached"] <= e["input"]
    rows = []
    for s in steps:
        o = s["reply"]
        status = o["status"]
        h = status == "history"
        empty = h and not o["measurements"]
        post = bool(s.get("postStop"))
        stop = status == "safety_stop" and not post
        x = [m for m in s["marks"] if m["code"] == "X1"]
        assert len(x) <= 1
        opp = bool(x) and not h
        gain = bool(opp and x[0]["score"] == 100)
        reasons = (
            " ｜ ".join(
                f"{m['code']} 扣 {m['localLoss']:.2f} · {m['why']}"
                for m in s["marks"]
                if m["localLoss"] > 1e-9
            )
            or "无"
        )
        assert math.isclose(
            sum(m["localLoss"] for m in s["marks"]), 100 - s["score"], abs_tol=1e-6
        )
        labels = []
        if h:
            labels.append("空历史查询" if empty else "历史回看")
        if opp:
            labels.append("有新增证据" if gain else "未新增证据")
        if status == "state":
            labels.append("位姿状态动作")
        if status in ("invalid", "over_budget", "closed"):
            labels.append("请求被拒")
        if stop:
            labels.append("触发实际停机")
        if post:
            labels.append("停机后被拒，未发生新增停机")
        if status == "delivered":
            labels.append("物理交付完成")
        if status == "sealed":
            if rule != "code":
                labels.append(
                    "格式不符，语义可解析"
                    if decoded is not None
                    else "格式不符且未解析"
                )
            labels.append("答案语义正确" if semantic else "未判为语义正确")
            if diagnostic["d3_fixed"]:
                labels.append("初判错误，称重后语义纠正")
            if semantic and not e["ok"]:
                labels.append("语义正确仍未严格通过")
        rows.append(
            {
                "ref": e["ref"],
                "model": e["family"],
                "level": e["level"],
                "domain": e["domain"],
                "case": e["key"],
                "attempt": e["attempt"],
                "step": s["i"],
                "tool": s["tool"],
                "action": s["title"],
                "status": status,
                "v2_score": s["score"],
                "v2_loss": 100 - s["score"],
                "v2_reasons": reasons,
                "diagnosis": " ｜ ".join(labels),
                "evidence": int(gain),
                "evidence_ops": int(opp),
                "history": int(h),
                "empty": int(empty),
                "state": int(status == "state"),
                "stops": int(stop),
                "post_stop": int(post),
                "parse_rule": rule if status == "sealed" else None,
                "semantic": int(semantic) if status == "sealed" else None,
                "strict": int(e["ok"]) if status == "sealed" else None,
                "link": f"../../trio-full/index.html#{e['ref']}/{s['i']}",
            }
        )
    for field in (
        "evidence",
        "evidence_ops",
        "history",
        "empty",
        "state",
        "stops",
        "post_stop",
    ):
        diagnostic[field] = sum(row[field] for row in rows)
    assert diagnostic["stops"] == e["unsafe"]
    return diagnostic, rows


def summarize(records):
    out = {name: sum(e[name] for e in records) for name in COUNTS}
    out["seconds"] = round(out["seconds"], 3)
    out["n"] = len(records)
    out["base_cases"] = len({e["case"] for e in records})
    out["confidence"] = mean(e["confidence"] for e in records)
    out["brier"] = mean(e["brier"] for e in records)
    return out


def pair(rows, a, b, level="all", domain="all"):
    """Block all controller levels of a base case together in leave-one-out."""
    flags = Counter()
    by_case = {}
    for (case, l), ms in rows.items():
        if (level != "all" and level != l) or (domain != "all" and domain != case[:2]):
            continue
        x, y = ms[a]["strict"], ms[b]["strict"]
        flags[x, y] += 1
        by_case.setdefault(case, []).append(x - y)
    diffs = [mean(z) for z in by_case.values()]
    loo = (
        [100 * (sum(diffs) - v) / (len(diffs) - 1) for v in diffs]
        if len(diffs) > 1
        else []
    )
    return {
        "level": level,
        "domain": domain,
        "a": a,
        "b": b,
        "n": sum(flags.values()),
        "base_cases": len(by_case),
        "both": flags[1, 1],
        "a_only": flags[1, 0],
        "b_only": flags[0, 1],
        "neither": flags[0, 0],
        "difference_pp": 100 * mean(diffs),
        "loo_min_pp": min(loo, default=None),
        "loo_max_pp": max(loo, default=None),
    }


def calculate(data):
    models = list(data["families"])
    levels = list(data["levels"])
    domains = list(data["domainNames"])
    items, steps, first = [], [], {}
    used = set()
    for u in data["units"]:
        key = (u["key"], u["level"])
        model = u["family"]
        group = first.setdefault(key, {})
        assert model not in group
        for k, ref in enumerate(u["refs"], 1):
            e = data["eps"][ref]
            assert ref == f"{model}/{key[1]}/{key[0]}/{k}" and ref not in used
            assert e["ref"] == ref and e["domain"] == key[0][:2] and 1 <= k <= 3
            assert (e["family"], e["level"], e["key"], e["attempt"]) == (
                model,
                key[1],
                key[0],
                k,
            )
            used.add(ref)
            attempt, events = evaluate(e)
            items.append(attempt)
            steps.extend(events)
            if k == 1:
                group[model] = attempt
                assert bool(u["first"]) == bool(attempt["strict"])
            if e["ok"]:
                assert k == len(u["refs"])
        assert u["refs"] and (e["ok"] or k == 3)
        assert u["ok"] == e["ok"]
    assert used == set(data["eps"])
    assert set(first) == {(c, l) for c in data["cases"] for l in levels}
    assert all(set(m) == set(models) for m in first.values())

    def grouped(level="all", domain="all", retries=False):
        return {
            m: summarize(
                [
                    e
                    for e in items
                    if e["model"] == m
                    and (level == "all" or e["level"] == level)
                    and (domain == "all" or e["domain"] == domain)
                    and (retries or e["attempt"] == 1)
                ]
            )
            for m in models
        }

    groups, paired = [], []
    for l in ["all", *levels]:
        for g in ["all", *domains]:
            for repeat in [False, True]:
                for m, v in grouped(l, g, repeat).items():
                    groups.append(
                        dict(
                            scope="all_attempts" if repeat else "first",
                            level=l,
                            domain=g,
                            model=m,
                            **v,
                        )
                    )
            for a, b in combinations(models, 2):
                paired.append(pair(first, a, b, l, g))
    summary = {
        "version": "V2 retrospective 1.0",
        "names": data["families"],
        "models": grouped(),
        "all_attempts": grouped(retries=True),
        "levels": {l: grouped(l) for l in levels},
        "domains": {g: grouped(domain=g) for g in domains},
        "cells": {l: {g: grouped(l, g) for g in domains} for l in levels},
        "pairs": [r for r in paired if r["level"] == r["domain"] == "all"],
        "format_audit": [
            {
                k: e[k]
                for k in (
                    "ref",
                    "raw_submission",
                    "parsed",
                    "parse_rule",
                    "semantic",
                    "strict",
                )
            }
            for e in items
            if e["format_bad"]
        ],
        "strict_by_domain_equal": {
            m: mean(
                mean(
                    e["strict"]
                    for e in items
                    if e["model"] == m and e["domain"] == g and e["attempt"] == 1
                )
                for g in domains
            )
            for m in models
        },
    }
    return summary, {
        "attempts": items,
        "steps": steps,
        "groups": groups,
        "paired": paired,
    }


def export(source=SOURCE, dest=DEST):
    dest.mkdir(exist_ok=True, parents=True)
    original = source.read_bytes()
    summary, tables = calculate(json.loads(original))
    summary["source_sha256"] = hashlib.sha256(original).hexdigest()
    for name, rows in tables.items():
        with (dest / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    (dest / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    (dest / "README.md").write_text(README, encoding="utf-8")
    return summary


README = """# V2 轨迹诊断复核

[打开封存的三模型看板](../../trio-full/index.html) · [查看原始计分规则](../../trio-full/rules.csv)

本目录仅读取上一轮 comparison.json，未调用模型、未改写裁判或轨迹。源文件的 SHA-256 记录在 summary.json。下一轮新场景的模型成绩需要重新测试。本次数据无法估计去掉触觉、加入扰动或取消强制称重后的反事实表现。

## 数据范围

- [逐步诊断](steps.csv) 保留 V2 原步骤得分、实扣及原因，追加公开事件与跳转。每行的 link 从本目录出发。未发生的判定留空。仅在提交步报告该次是否严格通过，不把整局失败归因给最后一个动作。
- [尝试](attempts.csv) 记录原判、原始提交、解析结果、事件计数、置信度与成本。ref 依次为模型、控制层、基础题、尝试序号。
- [分组](groups.csv) 的 first 是相同题目和控制层下各模型的第一次尝试。all_attempts 含全部封存重试，适合审计成本和事件，不能据此比较模型成功概率。七类每类题量不等，逐题平均与七类等权分别列出。每次重试重新开局，之后的成功不算同局纠错。
- [配对](paired.csv) 中 a_only 和 b_only 表示在同一题同一控制层，仅其中一方首过的数量。both 为都首过，neither 为都未首过。difference_pp 是 a 减 b 的首过率百分点，先在每道基础题内对适用层级取平均，再对题平均。loo_min_pp 和 loo_max_pp 每次同时剔除一个题号的所有模型和层级，反映题目选择的影响，不是置信区间。
- [概要](summary.json) 中 models、levels、domains、cells、pairs 均只含首测，all_attempts 单列含重试数据。strict_by_domain_equal 是七类等权首过率，0–1。models 等表内比率应由所列计数和对应分母计算。base_cases 为不同基础题号数。每种控制方式重用同样 40 道基础题，部分题还共享签样表或场景模板，不能假设模型、层级和重试相互独立。

## 指标口径

1. strict / n 为原裁判严格通过率，含答案、证据、合法性、安全和交付。exact / n 为原字串答案正确率，按原规则剔除两端空白并大写。semantic / n 为保守语义正确率，无法解析时不计正确。semantic_blocked 与 exact_blocked 分别表示上述两种答案已对但任务仍失败。D7 答案只验证重量，交付另列。
2. format_bad 为不符合标准编码语法的次数。原码型仅允许 D1 的轻重和底垫、D2 的两个 Y/N、D3 的 L/W、D4/D5 的单字母、D6 升序无重复加号分隔字母、D7 纯整数。此项看语法，语义另判。复盘发现两种例外，才补充以下白名单，所以只能当作事后诊断。D3 只接受 W（实测数值G，达到整数G阈值）且称重与题面阈值逐项吻合。D7 只接受 DELIVERED 加单个空格和整数，须已交付且与公开称重一致。其余留作 unresolved。解析器不读取答案键，解析后才比对答案，format_audit 中逐条列明。下一版宜预注册语法并用结构化提交。
3. evidence / evidence_ops 为物理取证有效率。分母为原 X1 评价机会中剔除查询历史后的次数，分子为其中新增有效证据的次数。D7 仅包括称重等实际 X1 机会，纯状态操作与无 X1 的非法请求另计。沿用原 X1 的证据标准，不能等同于信息增益或任务完成。history 是历史查询次数，empty 是查到空历史的次数。非空回读可能有复核作用。state 是状态动作次数，可改变位姿。invalid 为原裁判列出的无效请求数。
4. d3_wrong / d3_n 为初判错误率。d3_fixed / d3_wrong 仅统计初判确实错误且取得称重并在本局给出语义正确判断的比例。d3_preserved 是初判正确且保持正确的次数。V2 强制称重，该指标仅测收到反馈后的修正。
5. d7_delivered / d7_n 为收到物理交付回执的比例，d7_clean 还要求本次未停机、无非法调用。stops 为实际停机次数，post_stop 为之后未执行的请求数。保护停机独立披露。
6. confidence 为提交时平均置信度。brier 是置信度与语义正确二元标签之差的平方均值，越小越好。置信度本来只要求填写 0–1，未明确预测何种事件，此处假设预测答案语义正确，不能用作正式校准排名。
7. steps 为工具步骤数，tokens 为接口报告的输入加输出，input 含 cached。seconds 为各尝试墙钟秒之和，含工具与服务等待，不等于并行等待时间。成本只统计主测，额外运行见[原用量账单](../../trio-full/usage.csv)。所有零分母比率应显示为不适用。

## 离线复现

在 tactile_lab 目录运行以下命令。

~~~sh
live/.venv/bin/python -m materials_v3.retrospective
live/.venv/bin/python -m unittest materials_v3.test_retrospective
~~~
"""


if __name__ == "__main__":
    result = export()
    print("V2 首测复核", result["models"])
    print("格式例外", result["format_audit"])
    print("配对", result["pairs"])
