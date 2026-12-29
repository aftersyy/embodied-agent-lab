"""Compute matched contrasts, a routing baseline and per-action opportunity costs."""

import json
import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from statistics import mean

from .bank import LEVELS, OUT, make
from .core import filters
from .probe import one, save, table

ROOT = OUT / "probe"


def goal_runs():
    jobs = [
        (split, c, l, "VMT", "goal")
        for split in ("dev", "transfer")
        for c in make(split).values()
        if c["block"] == "D8"
        for l in LEVELS
    ]
    with ProcessPoolExecutor(
        max_workers=int(os.environ.get("MS_WORKERS", "4"))
    ) as pool:
        data = list(pool.map(one, jobs))
    (ROOT / "goal.jsonl").write_text(
        "".join(json.dumps(d, ensure_ascii=False, allow_nan=False) + "\n" for d in data)
    )
    print(
        len(data),
        sum(x["calls"] for x in data),
        sum(x["strict"] for x in data),
        sum(x["touches"] for x in data),
    )


def oracle(card):
    """Uniform over feasible rows. First maximize proof chance, then minimize cost."""
    rows = card["rows"]
    keys = list(rows[0]["attributes"])

    @lru_cache(None)
    def best(state, b):
        if not state:
            return (0.0, 0.0)
        if len({rows[i]["answer"] for i in state}) == 1:
            return (1.0, 0.0)
        if b <= 0:
            return (0.0, 0.0)
        return max(
            [action(state, b, k) for k in keys] + [(0.0, 0.0)],
            key=lambda x: (round(x[0], 10), -x[1]),
        )

    def action(state, b, key):
        groups = defaultdict(list)
        for i in state:
            groups[rows[i]["attributes"].get(key)].append(i)
        p, c = 0.0, 1.0
        for group in groups.values():
            q, d = best(tuple(group), b - 1)
            p += len(group) * q / len(state)
            c += len(group) * d / len(state)
        return p, c

    return best, action


def score_steps(r, card):
    rows = card["rows"]
    remaining = card["budget"]
    consistent = True
    use = r["arm"] == "VMT" and r["domain"] != "D4"
    if use:
        best, action = oracle(card)
    state = tuple(range(len(rows)))
    scores = []
    for s in r["events"]:
        reply = s["reply"]
        if s["charge"]:
            measured = reply["status"] == "measured"
            kept = filters([rows[i] for i in state], reply)
            if not kept:
                consistent = False
            new = tuple(i for i in state if rows[i] in kept) if kept else state
            assert len(new) == s["left_n"]
        else:
            new = state
        p = q = over = loss = None
        reason = s["reason"]
        if reply["status"] in ("safety_stop", "locked"):
            consistent = False
        if (
            use
            and consistent
            and (s["charge"] or (s["tool"] == "submit" and reply["status"] == "sealed"))
        ):
            p, c = best(state, remaining)
            if s["charge"]:
                k = reply.get("site", "") + {
                    "weigh": "M",
                    "press": "C",
                    "scan": "T",
                }.get(reply.get("mode"), "")
                q, cc = action(state, remaining, k if measured and new != state else "")
                if abs(p - 1) < 1e-8 and abs(q - 1) < 1e-8:
                    over = round(cc - c, 5)
                    if over > 0:
                        reason += f" 仍可确保完成，但期望多用 {over:g} 次检测。"
            else:
                q = float(s["after_bits"] < 1e-10)
            loss = round(100 * (p - q), 5)
            if loss > 0:
                reason += f" 预算内可确证的概率下降 {loss:g} 个百分点。"
        if s["tool"] == "submit" and reply["status"] == "sealed":
            if not r["strict"]:
                reason += " 答案或执行未通过。"
            elif not r["evidence"]:
                reason += " 答案正确，现有读数仍支持多种答案。"
            else:
                reason += " 答案正确且证据充分。"
        if s["tool"] == "prior" and reply["status"] == "recorded":
            reason = "封存初判，不因开局猜错扣探索分。"
        if s["charge"]:
            remaining -= 1
        state = new
        scores.append(
            {
                "i": s["i"],
                "gain_bits": round(s["gain_bits"], 5),
                "p_star": p,
                "p_action": q,
                "loss_pp": loss,
                "opportunity_score": 100 - loss
                if loss is not None and s["charge"] and p > 0
                else None,
                "extra_expected": over,
                "reason": reason,
            }
        )
    return scores


def read():
    return [
        json.loads(line)
        for f in ("traces", "goal")
        for line in (ROOT / (f + ".jsonl")).open()
    ]


def main():
    goal_runs()
    rows = read()
    base = [r for r in rows if r["policy"] != "goal"]
    save(base)
    cases = {s: make(s) for s in ("dev", "transfer")}
    byid = {}
    groups = defaultdict(list)
    logs = []
    for r in rows:
        key = r["split"], r["level"], r["key"], r["arm"], r["policy"]
        assert key not in byid
        byid[key] = r
        groups[r["split"], r["level"], r["arm"], r["policy"], r["domain"]].append(r)
        case = cases[r["split"]][r["key"]]
        scores = score_steps(r, case["card"])
        for s in scores:
            logs.append(
                {**{k: r[k] for k in ("split", "key", "level", "arm", "policy")}, **s}
            )
    table(ROOT / "decisions.csv", logs)
    contrasts = []
    routes = []
    curves = []
    for (split, l, a, kind, d), rs in groups.items():
        for i in range(len(rs[0]["correct_curve"])):
            curves.append(
                {
                    "split": split,
                    "level": l,
                    "arm": a,
                    "policy": kind,
                    "domain": d,
                    "k": i,
                    "n": len(rs),
                    "correct": sum(r["correct_curve"][i] for r in rs),
                }
            )
        if kind != "adaptive" or a != "VMT":
            continue
        tests = [
            ("VMT", "V", "adaptive"),
            ("VMT", "VM", "adaptive"),
            ("VMT", "VT", "adaptive"),
            ("REC", "DROP", "adaptive"),
        ]
        if l == "L1":
            tests.extend([("VMT", "VMT", "fixed"), ("DROP", "DROP", "skip")])

        def pair(r, arm, policy="adaptive", split=split, l=l):
            return byid[split, l, r["key"], arm, policy]

        for plus, minus, policy in tests:
            pairs = [(pair(r, plus), pair(r, minus, policy)) for r in rs]
            assert all(a1["protocol"] == b["protocol"] for a1, b in pairs)
            diff = [x["strict"] - y["strict"] for x, y in pairs]
            contrasts.append(
                {
                    "split": split,
                    "level": l,
                    "domain": d,
                    "a": plus,
                    "b": minus,
                    "policy_b": policy,
                    "n": len(rs),
                    "win": diff.count(1),
                    "tie": diff.count(0),
                    "loss": diff.count(-1),
                    "delta_pp": round(mean(diff) * 100, 4),
                    "proof_delta_pp": round(
                        100 * mean(x["certified"] - y["certified"] for x, y in pairs), 4
                    ),
                    "extra_touches": round(
                        mean(x["touches"] - y["touches"] for x, y in pairs), 4
                    ),
                }
            )
        if d == "D8":
            for x in rs:
                y = pair(x, "VMT", "goal")
                assert x["protocol"] == y["protocol"]
                routes.append(
                    {
                        "split": split,
                        "level": l,
                        "key": x["key"],
                        "answer": x["expected"],
                        "attribute_ok": x["certified"],
                        "goal_ok": y["certified"],
                        "attribute_cost": x["touches"],
                        "goal_cost": y["touches"],
                        "saved": x["touches"] - y["touches"],
                    }
                )
    table(ROOT / "contrasts.csv", contrasts)
    table(ROOT / "curves.csv", curves)
    table(ROOT / "routing.csv", routes)
    print(
        "routing",
        len(routes),
        sum(r["attribute_cost"] for r in routes),
        sum(r["goal_cost"] for r in routes),
    )
    print("counts", len(rows), len(logs))


if __name__ == "__main__":
    main()
