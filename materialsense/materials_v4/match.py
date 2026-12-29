"""D10. Blind reference retrieval across distinct repeats of actual sliding trials."""

import itertools
import json
import random
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
from statistics import mean

import jsonschema

from materials_v3.bank import digest
from materials_v3.core import finite

from .assembly import spec
from .fixture import OUT, dump, table

ROOT = OUT / "match"
CONDS = {"X": "S04", "Y": "S08"}
SLOTS = "UVW"
TASK = (
    "在 U、V、W 三块样片中找出与签样同一实物的样片。不同次独立滑动有测量误差。"
    "X 和 Y 表示两个方向，名义 4 N、4 mm/s。每个数为轴向阻力与法向力之比，保留两位小数。"
    "签样和候选取自不同次采集。位置已打乱，不可按顺序推断。每个位置和方向的组合只能查询一次。"
    "提交位置及正确概率。若没有签样信息，也请给出当前最佳猜测。"
)


@lru_cache(None)
def records():
    all_records = json.loads((OUT / "leather/records.json").read_text())
    data = {
        (r["sample"], r["repeat"], r["condition"]): r
        for r in all_records
        if r["condition"] in CONDS.values() and r["valid"]
    }
    assert len(data) == 18
    return data


def reading(s, r, a):
    return round(records()[s, r, CONDS[a]]["ratio"], 2)


def orders():
    rows = list(
        itertools.product(
            "ABC", itertools.permutations([1, 2, 3], 2), itertools.permutations("ABC")
        )
    )
    random.Random(7191).shuffle(rows)
    return {f"R{i:03}": (s, rs, perm) for i, (s, rs, perm) in enumerate(rows, 1)}


class Match:
    def __init__(self, key, mode="B"):
        if mode not in ("A", "blank", "B"):
            raise ValueError(mode)
        self.key = key
        self.mode = mode
        s, (src, dst), order = orders()[key]
        self.target = SLOTS[order.index(s)]
        self.order = order
        self.ref = s
        self.src = src
        self.dst = dst
        self.clean = all(
            abs(records()[x, r, t]["normal_N"] / 4 - 1) <= 0.25
            for r in (src, dst)
            for x in "ABC"
            for t in CONDS.values()
        )
        self.left = 6 if mode == "B" else 0
        self.used = set()
        self.done = False
        self.invalid = False
        self.final = None
        self.events = []
        tools = {
            "submit": spec(
                "选择匹配位置并封存",
                {
                    "slot": {"enum": list(SLOTS)},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            )
        }
        if mode == "B":
            tools["probe"] = spec(
                "读取一次已采集的独立滑动",
                {
                    "slot": {"enum": list(SLOTS)},
                    "axis": {"enum": list(CONDS)},
                    "intent": {"type": "string", "minLength": 1, "maxLength": 160},
                },
            )
        self.public = {
            "task": TASK,
            "tools": tools,
            "budget": self.left,
            "reference": {a: reading(s, src, a) for a in CONDS}
            if mode != "blank"
            else None,
            "fixed": {
                u: {a: reading(v, dst, a) for a in CONDS}
                for u, v in zip(SLOTS, order, strict=True)
            }
            if mode != "B"
            else {},
        }

    def opening(self):
        return deepcopy(self.public)

    def step(self, name, args):
        if self.done:
            return {"status": "closed"}
        schema = self.public["tools"]
        ok = (
            isinstance(name, str)
            and name in schema
            and finite(args)
            and jsonschema.Draft202012Validator(schema[name]["input_schema"]).is_valid(
                args
            )
        )
        if ok and name == "submit":
            self.done = True
            self.final = deepcopy(args)
            o = {"status": "sealed"}
            why = "封存位置，按采集时的实体身份核对。"
        elif ok and (args["slot"], args["axis"]) not in self.used and self.left > 0:
            slot = args["slot"]
            a = args["axis"]
            self.used.add((slot, a))
            self.left -= 1
            ratio = reading(self.order[SLOTS.index(slot)], self.dst, a)
            o = {"status": "measured", "slot": slot, "axis": a, "ratio": ratio}
            why = f"与同方向签样读数绝对差 {abs(ratio - self.public['reference'][a]):.2f}。差值小也可能来自另一块皮革。"
        else:
            self.invalid = True
            o = {"status": "invalid"}
            why = "字段错误或重复读取，严格通过记零。"
        o.update(remaining=self.left)
        self.events.append(
            {
                "tool": str(name) if ok else "?",
                "args": deepcopy(args) if ok else {},
                "reply": deepcopy(o),
                "why": why,
            }
        )
        if len(self.events) >= 8:
            self.done = True
        return o

    def assess(self):
        if not self.done:
            raise RuntimeError("seal first")
        x = (self.final or {}).get("slot")
        hit = x == self.target
        return {
            "key": self.key,
            "mode": self.mode,
            "source_repeat": self.src,
            "candidate_repeat": self.dst,
            "consistent_load": int(self.clean),
            "anon": self.ref,
            "expected": self.target,
            "answer": x,
            "hit": int(hit),
            "quality": int(hit and not self.invalid),
            "queries": len(self.used),
            "brier": (self.final["confidence"] - int(hit)) ** 2 if self.final else None,
            "events": deepcopy(self.events),
        }


def policy(o, call, kind):
    ref = o["reference"]
    fixed = o["fixed"]

    def select(who, p):
        call("submit", {"slot": who, "confidence": p})

    if ref is None:
        return select("U", 1 / 3)

    def distance(u, a):
        v = (
            fixed[u][a]
            if fixed
            else call("probe", {"slot": u, "axis": a, "intent": "对比同向签样阻力比"})[
                "ratio"
            ]
        )
        return round(abs(v - ref[a]), 2)

    axes = {"all": "XY", "y": "Y", "x": "X"}.get(kind)
    if axes:
        cost = {u: round(sum(distance(u, a) for a in axes), 2) for u in SLOTS}
    else:
        # Scan across one axis, then compare close contenders along the other.
        first = "X" if ref["X"] >= 0.64 else "Y"
        second = "Y" if first == "X" else "X"
        cost = {u: distance(u, first) for u in SLOTS}
        tied = [u for u in SLOTS if cost[u] <= min(cost.values()) + 0.015]
        if len(tied) > 1:
            cost = {u: round(cost[u] + distance(u, second), 2) for u in tied}
    best = [u for u, v in cost.items() if v == min(cost.values())]
    return select(best[0], 0.90 if len(best) == 1 else 1 / len(best))


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    rows = []
    groups = defaultdict(list)
    for key in orders():
        for mode, k in [
            ("A", "all"),
            ("blank", "all"),
            ("B", "x"),
            ("B", "y"),
            ("B", "all"),
            ("B", "selective"),
        ]:
            m = Match(key, mode)
            o = m.opening()
            policy(o, m.step, k)
            r = {
                "policy": k,
                "protocol": digest(o),
                "fixed_count": len(o["fixed"]) * 2,
                "reference": o["reference"],
                "fixed": o["fixed"],
                **m.assess(),
            }
            rows.append(r)
            for split in ("all", "matched" if m.clean else "offload"):
                groups[split, mode, k].append(r)
    summary = []
    for (split, mode, k), rr in groups.items():
        g = defaultdict(list)
        for r in rr:
            g[r["anon"], r["source_repeat"], r["candidate_repeat"]].append(r)
        summary.append(
            {
                "split": split,
                "mode": mode,
                "policy": k,
                "n": len(rr),
                "correct": sum(r["quality"] for r in rr),
                "mean_queries": round(mean(r["queries"] for r in rr), 3),
                "fixed_count": rr[0]["fixed_count"],
                "blocks": len(g),
                "invariant_correct": sum(
                    all(r["quality"] for r in rs) for rs in g.values()
                ),
            }
        )
    assert all(len(r) == 6 for r in g.values())
    assert all(
        x["answer"] == y["answer"] for x, y in zip(rows[::6], rows[4::6], strict=True)
    )
    dump(ROOT / "summary.json", summary)
    dump(ROOT / "traces.json", rows)
    table(
        ROOT / "episodes.csv",
        [{k: v for k, v in r.items() if k != "events"} for r in rows],
    )
    table(
        ROOT / "steps.csv",
        [
            {"key": r["key"], "mode": r["mode"], "policy": r["policy"], "step": i, **e}
            for r in rows
            for i, e in enumerate(r["events"], 1)
        ],
    )
    for g in summary:
        if g["split"] != "offload":
            print(*g.values())


if __name__ == "__main__":
    main()
