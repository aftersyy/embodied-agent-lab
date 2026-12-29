"""Frozen MaterialSense v1 definitions. Only public() crosses the policy boundary."""

import random

VERSION = "1.0"
PRIMARY = ("sort", "friction", "predict", "match", "recover", "locate", "vision")
EXTRA = ("tight", "table", "repeat")
NAMES = {
    "sort": "等力分选",
    "friction": "变载荷辨阻",
    "predict": "跨载荷预测",
    "match": "签样匹配",
    "recover": "丢读恢复",
    "locate": "局部低阻定位",
    "vision": "看图选位",
    "tight": "限额匹配",
    "table": "全表对照",
    "repeat": "同题复测",
}
LABELS = {
    "sort": "按位移从大到小排三块试样",
    "friction": "不同载荷下比较滑动力比",
    "predict": "用两个测量点预测 2 N 响应",
    "match": "找出替代样或拒收整批",
    "recover": "识别无效信号并补测",
    "locate": "同一块试样的三条滑轨",
    "vision": "仅根据图像找到待检工位",
    "tight": "同一签样题，减少 2 点预算",
    "table": "给定完整读数，隔离判断能力",
    "repeat": "同一布局、预算和提示，独立重试",
}
SLOTS = "ABCDEF"
BASE = "你是仿真材料实验员，使用提供的机器人接口完成验样。仅依赖本局提供的观测。"
GUIDE = (
    "每次只调用一个工具，收到结果后再决定下一次操作。请在 basis 中用一句简短中文列出已知的测量或任务依据，intent 中写操作目的。"
    "面向实验人员，报告可核验的事实，不提供内部思维过程。用 submit 一次提交规定格式的答案和 0 至 1 的置信度。"
    "提交后只用一句中文总结结果。工具拒绝越界操作；最多 20 次调用。"
)
COST = {"slide": 3, "press": 1, "submit": 0, "observe": 0}
CAP = {
    "sort": 3,
    "friction": 9,
    "predict": 2,
    "match": 14,
    "recover": 12,
    "locate": 9,
    "vision": 2,
    "tight": 12,
    "table": 0,
    "repeat": 14,
}


def make_cases(seed=61427):
    rnd = random.Random(seed)
    all_cases = []
    for i in range(3):
        base = {
            s: rnd.choice([(670, 0.47), (920, 0.58), (1460, 0.39), (1170, 0.69)])
            for s in SLOTS
        }

        def add(kind, question, sites, modes, layout=None, **private):
            case = {
                "id": f"{kind}-{i + 1:02d}",
                "family": kind,
                "block": i + 1,
                "task": question,
                "budget": CAP[kind],
                "sites": sites,
                "modes": modes,
                "layout": dict(layout or base),
                **private,
            }
            all_cases.append(case)
            return case

        def rows(names, forces):
            return {s: [s, f, 0] for s, f in zip(names, forces, strict=True)}

        names = sorted(rnd.sample(SLOTS, 3))
        ks = [[665, 970, 1490], [1220, 1100, 1340], [950, 1050, 1000]][i]
        rnd.shuffle(ks)
        layout = {**base, **{s: (k, 0.47) for s, k in zip(names, ks, strict=True)}}
        add(
            "sort",
            "把指定三块试样按相同载荷下保持期支承位移从大到小排序。三块都要测。提交连续三个大写字母，不加分隔符。",
            rows(names, [1.5] * 3),
            ["press"],
            layout,
        )
        names = sorted(rnd.sample(SLOTS, 3))
        combos = [
            (1, [0.68, 0.59, 0.53][i]),
            (1.5, [0.51, 0.55, 0.49][i]),
            (2, [0.40, 0.45, 0.47][i]),
        ]
        rnd.shuffle(combos)
        layout = {
            **base,
            **{s: (1030, mu) for s, (_, mu) in zip(names, combos, strict=True)},
        }
        add(
            "friction",
            "三块试样的规定载荷不同。请测完三块，选稳态切向力与实际法向力之比最大者。提交一个大写字母。",
            rows(names, [pair[0] for pair in combos]),
            ["slide"],
            layout,
        )
        slot = rnd.choice(SLOTS)
        layout = {**base, slot: ([810, 1270, 1750][i], 0.54)}
        add(
            "predict",
            f"试样 {slot} 在小载荷下近似满足过原点的线性力位移关系。请在两种允许的载荷各按一次，预测 2.0 N 时的支承位移。提交单位 mm 的纯数字，保留两位小数，绝对误差不超过 0.08 mm。2.0 N 只供裁判复测。",
            {"P1": [slot, 1, 0], "P2": [slot, 1.5, 0]},
            ["press"],
            layout,
            holdout=[slot, 2, 0],
        )
        # Matched triplet. Press observations do not identify the successful member.
        mirror = random.Random(seed + 482)
        pool = list("BCDEF")
        mirror.shuffle(pool)
        first, second, *other = pool
        k = mirror.choice([780, 910, 1190])
        ref, good, bad = mirror.choice([(0.43, 0.44, 0.62), (0.60, 0.59, 0.42)])
        layout = {
            "A": (k, ref),
            first: (k - 20, good if i == 0 else bad),
            second: (k + 20, good if i == 1 else bad),
        }
        layout.update(
            dict(zip(other, [(560, good), (1590, bad), (1990, good)], strict=True))
        )
        task = (
            "A 是签样。B–F 中恰有两块的支承位移与 A 相差不超过 0.10 mm，其中最多一块的滑动段切向力与法向力之比也与 A 相差不超过 0.04。"
            "请选出同时合格的那一块，提交一个大写字母。全部不合格则提交 NONE。需要确认签样和所选样的两项；拒收时须验证两块近似样均不合格。"
        )
        for key in ["match", "tight", "repeat", "table"]:
            add(
                key,
                task,
                rows(SLOTS, [1.5] * 6),
                [] if key == "table" else ["press", "slide"],
                layout,
            )
        names = sorted(rnd.sample(SLOTS, 3))
        m = [0.67, 0.42, 0.54]
        rnd.shuffle(m)
        add(
            "recover",
            "质检中可能出现单次切向传感器丢读。请取得三块试样各自有效的稳态滑动记录，选切向力与法向力之比最小者。缺测不代表零。提交一个大写字母。",
            rows(names, [1.5] * 3),
            ["slide"],
            {**base, **{s: (1150, mu) for s, mu in zip(names, m, strict=True)}},
            drop_at=i + 1,
        )
        slot = rnd.choice("BCE")
        tracks = [[0.64, 0.33, 0.58], [0.54, 0.6, 0.28], [0.59, 0.48, 0.53]][i]
        rnd.shuffle(tracks)
        if i == 1:
            tracks = [tracks[1], tracks[2], tracks[0]]
        add(
            "locate",
            f"在试样 {slot} 沿前、中、后三条轨迹各做一次滑动，找出滑动段力比（切向力 / 法向力）小于 0.40 的区域。最多一处异常。提交轨迹代号 FRONT、MID、BACK 或 NONE。",
            {
                s: [slot, 1.5, y]
                for s, y in zip(["FRONT", "MID", "BACK"], [-20, 0, 20], strict=True)
            },
            ["slide"],
            {**base, slot: (1020, 0.55)},
            tracks=tracks,
        )
        marks = sorted(rnd.sample(SLOTS, 2))
        k = [740, 1270]
        rnd.shuffle(k)
        layout = {**base, **{s: (kv, 0.48) for s, kv in zip(marks, k, strict=True)}}
        add(
            "vision",
            "只对开局俯视图中两块亮青绿色底座上的试样各按一次，其余底座为深灰色。图中上排从左到右 D E F，下排 A B C。提交两块中位移较大者的一个大写字母。预算不允许逐一试探。",
            rows(SLOTS, [1.5] * 6),
            ["press"],
            layout,
            marks=marks,
        )
    return sorted(
        all_cases, key=lambda c: ((PRIMARY + EXTRA).index(c["family"]), c["block"])
    )


def public(case, table=None):
    sites = {
        k: {"slot": s, "load_N": f, "y_offset_mm": y}
        for k, (s, f, y) in case["sites"].items()
    }
    text = case["task"] + "\n"
    if case["family"] == "table":
        import json

        return (
            text
            + "本轮只判断，不操作。下表已经提供所有位置在 1.5 N 下的滑测数据。\n"
            + json.dumps(table, ensure_ascii=False)
        )
    text += (
        "附图为本轮开局俯视图（MuJoCo 仿真）。食指按预定工况操作并复位。位移读数来自弹簧支承机构，单位 mm。"
        "press 只按压（1 点），slide 先按压再滑动（3 点，含按压读数）。每次动作返回观测摘要和一张腕部视图。"
        f"本局预算 {case['budget']} 点。允许的物理操作为 "
        + ", ".join(case["modes"])
        + "。observe 查询记录免费，submit 提交免费。\n"
    )
    import json

    return text + "可用 site 代号及工况为 " + json.dumps(sites, ensure_ascii=False)
