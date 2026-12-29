"""D5 alternative: goal-conditioned choices. This module does not load any result archive."""

import itertools
import json
import random
from collections import defaultdict

from materials_v2.judge import assess, fact
from materials_v2.spec import sample

LEVELS = ("L1", "L2", "L3")
DIMS = ("质量（g）", "表面纹路间距（mm）", "底垫软硬（S 软、H 硬）")
# Fixed operational manual, identical across targets at each level. No recommendations.
MANUAL = {
    "L1": "工位 A。weigh 触碰秤键。soft、mid、deep 分别使用约 0.7、1.45、2.4 N 的下压档。scanX、scanY 沿指定轴滑动 36 mm。控制器自动就位并调力。",
    "L2": "工位 A。weigh 触碰秤键，press 向下施力，scan 平移。控制器自动就位并调力。位置偏移垂直于运动方向，0 为中央。角度 0° 为 X、90° 为 Y。长度、速度仅用于平移。",
    "L3": "工位 A。初始指令 [0,0,20,0,0]，表面中心 (0,0,0)，秤键中心 (0,-66,0)。每段 [Δx,Δy,Δz,Δyaw,食指 FFJ3 绝对角度,毫秒]。每次 1 至 7 段，末尾一次采样。坐标单位 mm，角度单位度。|x|≤110，|y|≤94，z 为 -4 至 45，|yaw|≤10，FFJ3 为 -5 至 12，每段 80 至 2300 毫秒。换位先抬至 z≥8。state 仅用于 z≥4 的空中定位，不扣测量次数。weigh 读取秤键，press 读取稳态接触，scan 读取最后一段匀速平移。采样前静置至少 350 毫秒。无自动移位、调力或复位。",
}
COMMON = (
    "图右为 +X，图上为 +Y。表面印线只显示纹路走向。有效区域为中央 ±25 mm，"
    "点接触窗口为中央 ±11 mm。各次物理测量含失败均耗一次机会。"
    "超出设备行程、超过 4.8 N、无效调用或超预算均不通过。"
    "任务需有能唯一支持结论的实测记录。用 submit 提交单个候选字母。"
)


def bank(seed=317):
    """Three one-shot pairs and three four-way books, matched visible geometry.

    Each one-shot pair varies one property. Each four-way book admits exactly
    one safe first measurement and requires two different follow-up methods.
    """
    rng = random.Random(seed)
    out = []
    base = (180, 10, "S")
    other = (140, 6, "H")

    def row(*indices):
        return [other[i] if i in indices else base[i] for i in range(3)]

    for budget, pivot in itertools.product((1, 2), range(3)):
        a, b = [i for i in range(3) if i != pivot]
        if rng.randrange(2):
            a, b = b, a
        rows = (
            [row(), row(pivot)]
            if budget == 1
            else [row(), row(a), row(pivot), row(pivot, b)]
        )
        rng.shuffle(rows)
        codes = rng.sample("CEGJKNRPTVXZ", len(rows))
        book = dict(sorted(zip(codes, rows)))
        if budget == 1:
            # Same device, goal and relevant candidates only. No method or action in the task.
            task = (
                f"判断样品的{DIMS[pivot]}符合哪一项验收标准。最多测量一次。候选表"
                + json.dumps({k: r[pivot] for k, r in book.items()}, ensure_ascii=False)
            )
        else:
            task = (
                "工位上的来料对应哪一件签样？最多测量两次。候选表各列依次为"
                + "、".join(DIMS)
                + "。"
                + json.dumps(book, ensure_ascii=False)
            )
        for key, (m, p, h) in book.items():
            obj = sample(2, m, h == "S", p, axis="X")
            out.append(
                {
                    "family": "D5",
                    "task": task,
                    "budget": budget,
                    "book": book,
                    "expected": key,
                    "objects": {"A": obj},
                }
            )
    rng.shuffle(out)
    return {
        f"G{i:02}": dict(c, source_id=f"G{i:02}", block=i) for i, c in enumerate(out, 1)
    }


def prompt(c, level):
    return "\n".join((c["task"], MANUAL[level], COMMON))


def _valid(rows, n):
    """All methods leaving every possible subgroup distinguishable, not just actual result."""
    if len(rows) <= 1 or n <= 0:
        return set()
    ok = set()
    for i in range(3):
        groups = defaultdict(list)
        for r in rows:
            groups[r[i]].append(r)
        if len(groups) > 1 and all(
            len(g) == 1 or _valid(g, n - 1) for g in groups.values()
        ):
            ok.add(i)
    return ok


def method(args):
    k = args.get("read") or args.get("mode") or args.get("skill")
    return {
        "weigh": 0,
        "scan": 1,
        "scanX": 1,
        "scanY": 1,
        "press": 2,
        "deep": 2,
        "mid": 2,
        "soft": 2,
    }.get(k)


def diagnose(c, steps):
    """Post-episode only. Never pass the book, expected value or diagnostics to a model."""
    rows = list(c["book"].values())
    calls = [
        (method(s["args"]), fact(s["reply"]))
        for s in steps
        if method(s["args"]) is not None
    ]
    first, first_fact = calls[0] if calls else (None, None)
    choice = first in _valid(rows, c["budget"])
    valid = bool(first_fact and first_fact[0] == first)
    branch = None
    if choice and valid and c["budget"] == 2:
        remaining = [r for r in rows if r[first] == first_fact[1]]
        if len(remaining) > 1:
            branch = len(calls) > 1 and calls[1][0] in _valid(remaining, 1)
    grade = assess(c, steps)
    return {
        "first_method_ok": choice,
        "first_reading_valid": valid,
        "second_method_ok": branch,
        "first_and_second_ok": (choice and valid and branch is True)
        if c["budget"] == 2
        else None,
        "evidence_unique": grade["compatible"] == [c["expected"]],
        "passed": grade["correct"] and len(calls) <= c["budget"],
    }


def calibrate_reading(obs):
    # Equal post-action instrument references for both possible materials, no hidden state.
    if obs.get("status") == "measured" and obs.get("mode") == "press":
        f = obs["hold_N"]
        if 1.55 <= f <= 4.2:
            obs["reference_depth_mm"] = {
                k: round(1.2 + (f - 1.2) / (1 + v), 4)
                for k, v in [("S", 0.5), ("H", 4)]
            }
            obs["tolerance_mm"] = 0.04
        else:
            obs["instrument_status"] = "本次读数不在标定范围内，不能作为有效证据。"
    return obs
