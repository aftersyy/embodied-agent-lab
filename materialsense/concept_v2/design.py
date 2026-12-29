"""Balanced four-hypothesis designs. Compare fixed probes to adaptive policies."""

import csv
import itertools as it
import json
from pathlib import Path

ROOT = Path(__file__).parent
TOOLS = ["weigh", "cross", "along", "light", "deep"]
# Each row is one complete, hypothetical SKU, not a material law.
BANK = [
    (
        "cup",
        "雾面竖棱杯",
        "杯身有纵向凸棱，杯底有一枚回弹垫。",
        "杯底垫",
        [
            ("C7", "常规玻璃杯，硬底垫", 250, 6, 0),
            ("C2", "配平树脂杯，软底垫", 250, 6, 1),
            ("C9", "金属内胆，玻璃感外壳", 460, 6, 0),
            ("C4", "配重玻璃杯，细棱外壳", 460, 3, 0),
        ],
    ),
    (
        "grip",
        "木纹弧柄",
        "顺着长轴有仿木凸纹，拇指位有独立按压垫。",
        "拇指垫",
        [
            ("H3", "原木握柄，宽纹硬垫", 230, 6, 0),
            ("H8", "轻塑料握柄，宽纹硬垫", 110, 6, 0),
            ("H1", "实心复合柄，细纹硬垫", 230, 3, 0),
            ("H6", "配重包胶柄，细纹软垫", 230, 3, 1),
        ],
    ),
    (
        "pad",
        "压纹皮面掌托",
        "拱面带细小皮纹和定向压棱，中央下方有支承层。",
        "中央支承层",
        [
            ("P5", "常规发泡底，宽纹", 180, 6, 1),
            ("P3", "轻量发泡底，宽纹", 140, 6, 1),
            ("P8", "刚性底托，宽纹", 180, 6, 0),
            ("P1", "刚性底托，细纹", 180, 3, 0),
        ],
    ),
]


def select(row):
    _, _, m, p, soft = row
    return dict(
        weigh=f"w{m}",
        deep=f"deep{soft}",
        light=f"light{soft}",
        along=f"along{p}",
        cross=f"cross{p}",
    )


def partition(ids, values, tests):
    groups = {}
    for i in ids:
        groups.setdefault(tuple(values[i][t] for t in tests), []).append(i)
    return list(groups.values())


def solve(v):
    ids = range(len(v))
    fixed = [(t, partition(ids, v, t)) for t in it.combinations(TOOLS, 2)]
    tree = {}
    for t in TOOLS:
        branches = {}
        for group in partition(ids, v, [t]):
            follow = [
                u
                for u in TOOLS
                if u != t and len(partition(group, v, [u])) == len(group)
            ]
            if not follow:
                break
            branches[format(v[group[0]][t], "g")] = dict(row_indices=group, next=follow)
        else:
            tree[t] = branches
    return dict(
        adaptive=tree,
        fixed_best_classes=max(len(g) for _, g in fixed),
        fixed_best_unique=max(sum(len(o) == 1 for o in g) for _, g in fixed),
        total=len(ids),
        fixed_test_count=len(fixed),
    )


def build():
    signals = json.loads((ROOT / "readings.json").read_text())
    cases = []
    with (ROOT / "试样设计表.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        w = csv.writer(stream)
        w.writerow(
            [
                "外观",
                "盲码",
                "设想的结构（仅裁判可见）",
                "质量 g",
                "侧纹节距 mm",
                "轻按位移 mm",
                "深按位移 mm",
                "按压位置",
            ]
        )
        for key, title, desc, spot, rows in BANK:
            values = [
                {t: signals[ch]["value"] for t, ch in select(r).items()} for r in rows
            ]
            check = solve(values)
            assert (
                len(check["adaptive"]) == 1
                and check["fixed_best_classes"] == 3
                and check["fixed_best_unique"] == 2
            )
            cards = []
            for row, v in zip(rows, values):
                code, material, *_ = row
                w.writerow(
                    [
                        title,
                        code,
                        material,
                        v["weigh"],
                        v["cross"],
                        v["light"],
                        v["deep"],
                        spot,
                    ]
                )
                cards.append(
                    dict(code=code, material=material, read=v, keys=select(row))
                )
            cases.append(
                dict(
                    id=key, title=title, desc=desc, spot=spot, cards=cards, checks=check
                )
            )
            print(key, check)
    (ROOT / "design.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2))
    f = ROOT / "interface.html"
    if f.exists():
        (ROOT / "两步验样.html").write_text(
            f.read_text()
            .replace("__CASES__", json.dumps(cases, ensure_ascii=False))
            .replace("__SIGNALS__", json.dumps(signals, separators=(",", ":")))
        )


if __name__ == "__main__":
    build()
