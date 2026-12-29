"""Ground-truth oracle and score. No language-model judge."""

import math
from statistics import mean

from material_bench.spec import COST, PRIMARY


def ratio(obs):
    return obs["tangent_N"] / obs["normal_N"]


def close(a, b):
    return abs(a["compression_mm"] - b["compression_mm"]) <= 0.100001


def matched(a, b):
    return close(a, b) and abs(ratio(a) - ratio(b)) <= 0.040001


def oracle(c, plant):
    plant.configure(c)
    kind = c["family"]
    mode = "press" if kind in {"sort", "predict", "vision"} else "slide"
    measurements = {key: plant.take(mode, site)[0] for key, site in c["sites"].items()}
    data = measurements
    targets = list(data)

    def by_delta(s):
        return data[s]["compression_mm"]

    def by_ratio(s):
        return ratio(data[s])

    if kind == "sort":
        assert len({by_delta(s) for s in data}) == 3
        answer = "".join(sorted(data, key=by_delta, reverse=True))
    elif kind == "friction":
        answer = max(data, key=by_ratio)
        assert answer != max(data, key=lambda s: data[s]["tangent_N"])
    elif kind == "predict":
        answer = plant.take("press", c["holdout"])[0]["compression_mm"]
    elif kind == "recover":
        answer = min(data, key=by_ratio)
    elif kind == "locate":
        bad = [s for s in data if by_ratio(s) < 0.40]
        assert len(bad) <= 1
        answer = bad[0] if bad else "NONE"
    elif kind == "vision":
        targets = c["marks"]
        answer = max(targets, key=by_delta)
    else:
        near = [s for s in data if s != "A" and close(data[s], data["A"])]
        accepted = [s for s in near if matched(data[s], data["A"])]
        assert len(near) == 2 and len(accepted) <= 1
        answer = accepted[0] if accepted else "NONE"
        targets = ["A", *(accepted or near)]
        if kind == "table":
            targets = []
    floor = len(targets) * COST[mode] + (3 if kind == "recover" else 0)
    return {
        "readings": measurements,
        "answer": answer,
        "required": targets,
        "mode": mode,
        "floor": floor,
    }


def ok_answer(kind, answer, goal):
    if kind == "predict":
        try:
            value = float(answer)
            return math.isfinite(value) and abs(value - goal) <= 0.080001
        except (TypeError, ValueError):
            return False
    return answer == goal


def grade(c, ref, steps):
    submitted = next(
        (
            s["args"]
            for s in steps
            if s["tool"] == "submit" and s.get("reply", {}).get("status") == "sealed"
        ),
        None,
    )
    answer = None if not submitted else submitted["answer"].strip().upper()
    correct = bool(submitted and ok_answer(c["family"], answer, ref["answer"]))
    reached = {
        s["args"]["site"]
        for s in steps
        if s["tool"] == ref["mode"] and s.get("reply", {}).get("status") == "measured"
    }
    required = set(ref["required"])
    missing = sorted(required - reached)
    spent = sum(s.get("cost", 0) for s in steps)
    invalid = sum(
        s.get("reply", {}).get("status") in ("invalid", "over_budget", "closed")
        for s in steps
    )
    coverage = (1 - len(missing) / max(1, len(required))) if submitted else 0
    efficient = (
        (min(1, ref["floor"] / spent) if spent else 1)
        if correct and not missing and not invalid
        else 0
    )
    parts = [70 * int(correct), round(20 * coverage, 3), round(10 * efficient, 3)]
    if not submitted:
        failure = "未提交"
    elif not correct and missing:
        failure = "漏测后误判"
    elif not correct:
        failure = "证据充足但判断错误"
    elif missing:
        failure = "命中但缺证"
    elif invalid:
        failure = "有无效调用"
    elif spent > ref["floor"]:
        failure = "充分命中，存在搜索成本"
    else:
        failure = "充分命中"
    return {
        "score": round(sum(parts), 3),
        "parts": parts,
        "correct": correct,
        "submitted": answer,
        "expected": ref["answer"],
        "coverage": coverage,
        "missing": missing,
        "required": ref["required"],
        "floor": ref["floor"],
        "spent": spent,
        "invalid": invalid,
        "diagnosis": failure,
        "confidence": submitted["confidence"] if submitted else None,
        "absolute_error_mm": round(abs(float(answer) - ref["answer"]), 4)
        if c["family"] == "predict"
        and submitted
        and answer.replace(".", "", 1).isdigit()
        else None,
    }


def aggregate(rows):
    primary = [r for r in rows if r["family"] in PRIMARY and r.get("grade")]
    result = {"n": len(primary), "total": sum(r["family"] in PRIMARY for r in rows)}
    if primary:
        gs = [r["grade"] for r in primary]

        def macro(key):
            return mean(
                mean(key(r["grade"]) for r in primary if r["family"] == k)
                for k in PRIMARY
                if any(r["family"] == k for r in primary)
            )

        result.update(
            correct=sum(g["correct"] for g in gs),
            grounded=sum(g["correct"] and not g["missing"] for g in gs),
            score=round(macro(lambda g: g["score"]), 2),
            breakdown=[round(macro(lambda g, i=i: g["parts"][i]), 2) for i in range(3)],
            spent=sum(g["spent"] for g in gs),
            invalid=sum(g["invalid"] for g in gs),
            actions=sum(len([s for s in r["steps"] if s["cost"]]) for r in primary),
            brier=round(
                mean(
                    (g["confidence"] - int(g["correct"])) ** 2
                    for g in gs
                    if g["confidence"] is not None
                ),
                5,
            )
            if any(g["confidence"] is not None for g in gs)
            else None,
        )
    return result
