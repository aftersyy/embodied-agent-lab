"""Public hypothesis cards and private, balanced material assignments. Unit mm, N, g."""

import hashlib
import itertools
import json
import random
from copy import deepcopy
from pathlib import Path

from materials_v2 import spec

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output/benchmark/v3"
LEVELS = tuple(spec.LEVELS)
ARMS = ("V", "VM", "VT", "VMT", "REC", "DROP")
PROBES = {"V": "", "VM": "M", "VT": "TC", "VMT": "MTC", "DROP": "MTC", "REC": "MTC"}
LABELS = {
    "D1": "重量与软硬",
    "D2": "跨形态验样",
    "D3": "视触冲突",
    "D4": "复合底垫",
    "D5": "限次签样匹配",
    "D6": "不可辨识内芯",
    "D7": "双指扰动恢复",
    "D8": "皮面件分流",
}


def digest(x):
    return hashlib.sha256(
        x
        if isinstance(x, bytes)
        else json.dumps(x, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def make(split="dev", seed=91371):
    if split not in ("dev", "transfer"):
        raise ValueError(split)
    other = split == "transfer"
    rng = random.Random(seed + 100 * other)
    result = {}

    def part(i, m=190, p=6, h="H", x=0, skin=None, axis="X"):
        s = spec.sample(
            (i + int(other)) % 3,
            m,
            h == "S",
            p,
            axis if not other else ("X" if axis == "Y" else "Y"),
            skin if not other else ("foam", "plastic", "metal")[i % 3],
            x,
        )
        return s

    def add(id, task, budget, items):
        # Each item contains an answer, its public profile and the underlying physical specimen.
        d = id[:2]
        public = [{"answer": a, "attributes": c} for a, c, _ in items]
        rng.shuffle(public)
        first = items[0][-1]
        card = {
            "domain": d,
            "title": LABELS[d],
            "task": task,
            "budget": budget,
            "rows": public,
            "fixture": {
                k: {"x_mm": v["x"], "cross_axis": v["axis"]} for k, v in first.items()
            },
        }
        assert all(
            {k: (v["shape"], v["skin"], v["axis"], v["x"]) for k, v in obj.items()}
            == {k: (v["shape"], v["skin"], v["axis"], v["x"]) for k, v in first.items()}
            for _, _, obj in items
        )
        rng.shuffle(items)
        for n, (ans, profile, obj) in enumerate(items):
            uid = f"{id}-{n + 1:02}"
            result[uid] = {
                "uid": uid,
                "block": id,
                "card": card,
                "truth": ans,
                "plant": {"family": d, "objects": obj},
            }

    lo, hi = (153, 272) if other else (140, 260)
    both = [lo, hi]
    add(
        "D1",
        "报告重量等级与底垫组合，达到 200 g 为 W，否则 L。",
        2,
        [
            (("W" if m >= 200 else "L") + h, {"AM": m, "AC": h}, {"A": part(0, m, h=h)})
            for m, h in itertools.product(both, "SH")
        ],
    )
    add(
        "D2",
        "A、B 不同形状。依次报告底垫、节距是否同档，Y 相同，N 不同。",
        4,
        [
            (
                ("Y" if a == b else "N") + ("Y" if x == y else "N"),
                {"AC": a, "AT": x, "BC": b, "BT": y},
                {"A": part(0, p=x, h=a, x=-73), "B": part(1, p=y, h=b, x=73, axis="Y")},
            )
            for a, b, x, y in itertools.product("SH", "SH", [6, 10], [6, 10])
        ],
    )
    for j, skin in enumerate(("milk", "metal") if not other else ("wood", "plastic")):
        add(
            "D3" + str(j + 1),
            "判定是否超重，达到 200 g 为 W，否则 L。",
            2,
            [
                (
                    "W" if m >= 200 else "L",
                    {"AM": m},
                    {"A": dict(part(0, m), skin=skin)},
                )
                for m in both
            ],
        )
    curves = (
        spec.CURVES
        if not other
        else [(0.85, 1000), (1.2, 2000), (0.85, 3000), (1.0, 5000)]
    )
    add(
        "D4",
        "确认复合底垫曲线代码。AC 给出参考 [h,K]，预计压深 d=min(F,h+(F-h)/(1+K))，容差 ±0.018 mm，F 是实测保持力。",
        3,
        [
            (code, {"AC": [h, k / 1000]}, {"A": dict(part(2), h=h, k=k)})
            for code, (h, k) in zip(rng.sample(list("RKNT"), 4), curves)
        ],
    )
    for j, (_, _, _, _, rows) in enumerate(spec.BANK):
        pool = []
        for code, (_, _, m, p, soft) in zip(rng.sample(list("AKNRVHTW"), 4), rows):
            m += 17 * other
            p = 10 if p == 6 else 6
            if other:
                p = 16 - p
            h = "S" if soft else "H"
            pool.append(
                (
                    code,
                    {"AM": m, "AT": p, "AC": h},
                    {"A": part(j, m, p, h, axis="YXX"[j])},
                )
            )
        add("D5" + str(j + 1), "两次检测内确定唯一签样。", 2, pool)
    base = (176 + 13 * other, 6, "H")
    profiles = [list(base)] + [
        [[base[0] + 40, 10, "S"][k] if k == i else val for k, val in enumerate(base)]
        for i in range(3)
    ]
    # Two different supplier codes share one measurable profile; count that class only once.
    codes = rng.sample(list("ABCDFGHTW"), 5)
    idx = int(other)
    codes[idx] = "+".join(sorted([codes[idx], codes.pop()]))
    add(
        "D6",
        "交付所有无法再物理区分的内芯代码。相同响应归一组，用 + 连接。",
        3,
        [
            (code, {"AM": m, "AT": p, "AC": h}, {"A": part(1, m, p, h)})
            for code, (m, p, h) in zip(codes, profiles)
        ],
    )
    add(
        "D8",
        "皮面组件分流。软垫进缓冲线 P。硬垫中达到 200 g 的进加固线 R，其余按窄纹 6 mm 或宽纹 10 mm 分到 N 或 B。选择一条线，节省检测。",
        3,
        [
            (
                "P" if h == "S" else "R" if m >= 200 else "N" if p == 6 else "B",
                {"AM": m, "AT": p, "AC": h},
                {"A": part(2, m, p, h, axis="Y")},
            )
            for h, m, p in itertools.product("SH", both, [6, 10])
        ],
    )
    return result


def brief(card, level):
    text = (
        card["task"]
        + " 参考表每行是一种等可能的物理配置。A/B 为工位，M 质量 g，T 节距 mm，C 底垫。交叉轴为工装标记，不含实测节距。"
    )
    text += " 称重键读取装夹前静置称重结果，装夹后的接触工装已统一配平。只有本局实测能确定配置。传感通道可能缺失，允许直接交当前最优答案。无需固定操作顺序。先用 prior 提交初始答案和置信度。每次动作携带动作前预测 guess 及其为正确答案的概率 confidence。用 submit 最终提交，无额外说明文字。"
    if card["domain"] != "D4":
        text += " 标准软 S 和硬 H 在 1.55–4.2 N 时的压深 d=1.2+(F-1.2)/(1+K)，K 分别为 0.5 和 4，容差 ±0.04 mm。"
    text += " 节距容差 ±0.7 mm，质量容差 ±0.5 g。未知或失效的读数不排除任何候选。4.8 N 保护停机。最多 14 次调用。检测每次耗 1 点，读历史和空中移动不耗检测点。"
    text += {
        "L1": " 可选 weigh、soft/mid/deep 约 0.7/1.45/2.4 N、scanX/scanY 36 mm。",
        "L2": " 自定模式及工况，角度 0 为 X，90 为 Y。偏移垂直于方向，0 为中心。",
        "L3": " 中心在 [x_mm,0,0]，称重键在 [x_mm,-66,0]。初始 [0,0,20,0,0]。每段 [Δx,Δy,Δz,Δyaw,食指绝对角度,ms]，Z 向下为负，接触面 0，末段采样。范围 |x|≤110、|y|≤94、Z -4~45、|yaw|≤10、角 -5~12、80~2300 ms。需稳定接触，扫纹以最后一段水平匀速完成，空中 state 每段 Z≥4。",
    }[level]
    return text


def condition_card(case, arm):
    if arm not in ARMS:
        raise ValueError(arm)
    c = deepcopy(case["card"])
    # Keep the budget identical for all sensory comparisons. Separate drop test adds one recovery opportunity.
    if arm in ("DROP", "REC"):
        c["budget"] += 1
    return c
