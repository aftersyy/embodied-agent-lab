"""Render the bilingual D9/D10 score plate directly from the local V4 pilot JSON.

Run /usr/bin/python3 -B -m pilot_v4.figure in tactile_lab. No HTML report dependency.
"""

import json
import math
from html import escape
from pathlib import Path
from xml.etree import ElementTree

OUT = Path(__file__).resolve().parents[1] / "output/benchmark/v4-trio"
W, H = 1520, 1284
INK = "#132c43"
MUTED = "#52697a"
LIGHT = "#d8e3eb"
SERIES = {
    "astra": ("Astra", "#2256bb", ""),
    "kimi": ("Kimi", "#b74a0b", "14 9"),
    "deepseek": ("DeepSeek", "#007966", "2 8"),
}
PANELS = {
    "assembly": (
        "D9",
        "皮面件装配验收",
        "Assembly inspection",
        ("A", "B", "drift", "masked"),
        12,
    ),
    "match": ("D10", "皮革签样匹配", "Leather matching", ("A", "B", "blank"), 36),
}
ENGLISH = {
    "固定通过": "Fixed pass",
    "主动通过": "Active pass",
    "偏移通过": "Drift pass",
    "按需触摸": "Probe selection",
    "检测安全": "Probe safety",
    "处置正确": "Decision accuracy",
    "主动置信": "Active confidence",
    "固定命中": "Fixed match",
    "主动命中": "Active match",
    "固定置信": "Fixed confidence",
    "合法操作": "Valid actions",
    "最弱样品": "Worst specimen",
}


def xy(point):
    return f"{point[0]:.2f},{point[1]:.2f}"


def at(x, y, r, i, n):
    a = math.tau * i / n
    return x + r * math.sin(a), y - r * math.cos(a)


def points(pts):
    return " ".join(map(xy, pts))


class Figure:
    def __init__(self):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">',
            '<title id="title">MaterialSense V4 · 装配验收与皮革签样匹配</title>',
            '<desc id="desc">三款模型的双任务雷达图及逐项数值表。各轴从中心的零分到外圈的一百分。</desc>',
            '<style>text{font-family:"Helvetica Neue",Arial,"PingFang SC","Noto Sans CJK SC",sans-serif;font-variant-numeric:tabular-nums}</style>',
            '<rect width="100%" height="100%" fill="white"/>',
        ]

    def text(
        self, x, y, value, size=21, color=INK, weight=500, anchor="start", tracking=0
    ):
        self.parts.append(
            f'<text x="{x:.2f}" y="{y:.2f}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" letter-spacing="{tracking}">{escape(str(value))}</text>'
        )

    def line(self, x, y, u, v, color=LIGHT, width=1.3):
        self.parts.append(
            f'<path d="M{x:.2f},{y:.2f} L{u:.2f},{v:.2f}" fill="none" stroke="{color}" stroke-width="{width}"/>'
        )

    def stroke(self, f, pts, closed=False):
        _, color, dash = SERIES[f]
        d = ("M" + " L".join(map(xy, pts))) + (" Z" if closed else "")
        style = f'stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="4.1" {style} stroke-linecap="round" stroke-linejoin="round"/>'
        )

    def marker(self, f, x, y, near=False):
        color = SERIES[f][1]
        if f == "astra":
            shape = f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{10.8 if near else 6.7}" fill="white" stroke="{color}" stroke-width="3.6"/>'
        elif f == "kimi":
            d = 5.9
            shape = f'<rect x="{x - d:.2f}" y="{y - d:.2f}" width="{2 * d}" height="{2 * d}" fill="white" stroke="{color}" stroke-width="3.2"/>'
        else:
            d = 4.9 if near else 8.1
            corners = points([at(x, y, d, i, 4) for i in range(4)])
            shape = f'<polygon points="{corners}" fill="{color}" stroke="white" stroke-width="1.1"/>'
        self.parts.append(shape)

    def chart(self, cx, cy, radar):
        radius = 187
        axes, values = radar["axes"], radar["values"]
        n = len(axes)
        for level in (100, 75, 50, 25):
            p = points(at(cx, cy, radius * level / 100, i, n) for i in range(n))
            fill = "#f4f8fb" if level in (100, 50) else "#ffffff"
            edge = "#99afc1" if level == 100 else "#c6d6e1"
            self.parts.append(
                f'<polygon fill="{fill}" points="{p}" stroke="{edge}" stroke-width="1.6"/>'
            )
        for i, a in enumerate(axes):
            x, y = at(cx, cy, radius, i, n)
            self.line(cx, cy, x, y, "#bdcfdb", 1.4)
            dx, dy = x - cx, y - cy
            anchor = "middle" if abs(dx) < 100 else "start" if dx > 0 else "end"
            off = 0 if anchor == "middle" else math.copysign(25, dx)
            baseline = 41 if anchor == "middle" and n == 7 else 34
            self.text(
                x + off,
                y + (baseline if dy > 100 else -22 if dy < -100 else 7),
                a["label"],
                23,
                INK,
                600,
                anchor,
            )
        for score in (0, 25, 50, 75):
            self.text(cx + 10, cy - radius * score / 100 + 6, score, 16, MUTED, 500)
        coords = {}
        for f in SERIES:
            if len(values[f]) != n:
                raise ValueError("inconsistent axis count")
            for score in values[f]:
                if score is not None and (
                    type(score) not in (float, int) or not 0 <= score <= 100
                ):
                    raise ValueError("score outside 0–100")
            pts = [
                at(cx, cy, radius * s / 100, i, n) if s is not None else None
                for i, s in enumerate(values[f])
            ]
            coords[f] = pts
            if None not in pts:
                self.parts.append(
                    f'<polygon points="{points(pts)}" fill="{SERIES[f][1]}" fill-opacity="0.035"/>'
                )
        for f, pts in coords.items():
            if None not in pts:
                self.stroke(f, pts, closed=True)
            else:
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    if a and b:
                        self.stroke(f, (a, b))
        for f, pts in coords.items():
            for i, p in enumerate(pts):
                if p is not None:
                    close = any(
                        g != f and other[i] and math.dist(p, other[i]) < 12
                        for g, other in coords.items()
                    )
                    self.marker(f, *p, near=close)

    def table(self, x, radar, task, counts):
        y = 762
        cols = [x + 365, x + 492, x + 620]
        self.text(x, y, "指标  /  Metric", 20, MUTED, 600)
        for pos, (label, color, _) in zip(cols, SERIES.values()):
            self.text(pos, y, label, 21, color, 700, "middle")
        self.line(x, y + 14, x + 680, y + 14, "#a9bdcd", 1.6)
        for j, axis in enumerate(radar["axes"]):
            label = axis["label"]
            row = y + 44 + j * 39
            self.parts.append("<g><title>" + escape(axis["desc"]) + "</title>")
            self.text(x, row, label, 21, INK, 550)
            self.text(x + 103, row, ENGLISH[label], 19, MUTED, 400)
            for pos, f in zip(cols, SERIES):
                v = radar["values"][f][j]
                self.text(
                    pos, row, "—" if v is None else f"{v:.2f}", 23, INK, 500, "middle"
                )
            self.parts.append("</g>")
            self.line(x, row + 12, x + 680, row + 12, "#e1e9ef", 1)
        y += 44 + 39 * len(radar["axes"])
        order = "A / B / 偏移 / 屏蔽" if task == "assembly" else "A / B / 无签样"
        self.text(x, y, "局数  ·  " + order, 18, MUTED, 500)
        for pos, f in zip(cols, SERIES):
            self.text(
                pos, y, "/".join(str(k) for k in counts[f]), 18, MUTED, 500, "middle"
            )
        if task == "match":
            self.text(
                x,
                y + 39,
                "屏蔽读数和无签样为对照条件，本图仅列出两组的局数。",
                18,
                MUTED,
                400,
            )


def render(data):
    summary = {(r["family"], r["task"], r["mode"]): r["n"] for r in data["summary"]}
    counts = {}
    complete = True
    total = 0
    for task, (_, _, _, modes, target) in PANELS.items():
        counts[task] = {}
        for f in SERIES:
            ns = [summary.get((f, task, m), 0) for m in modes]
            if any(type(v) is not int or not 0 <= v <= target for v in ns):
                raise ValueError("unexpected pilot counts")
            if sum(ns) != summary.get((f, task, "ALL"), 0):
                raise ValueError("summary inconsistent")
            complete = complete and all(v == target for v in ns)
            total += sum(ns)
            counts[task][f] = ns
    fig = Figure()
    fig.text(
        52,
        44,
        "MATERIALSENSE   /   V4     •     PILOT",
        17,
        "#235b8c",
        700,
        tracking=1.8,
    )
    fig.text(52, 96, "触觉探索与材料决策", 40, INK, 700)
    fig.text(436, 94, "Tactile exploration and decision-making", 26, MUTED, 400)
    status = f"{total} / 468 局" if complete else f"未完成   ·   {total} / 468 局"
    fig.text(W - 52, 48, status, 23, "#14675d" if complete else "#a13e06", 700, "end")
    fig.text(W - 52, 92, "外圈 100 分   ·   越高越好", 21, MUTED, 500, "end")
    for x, f in zip((55, 501, 940), SERIES):
        fig.stroke(f, [(x, 144), (x + 72, 144)])
        fig.marker(f, x + 36, 144)
        fig.text(x + 88, 152, data["names"][f], 23, SERIES[f][1], 650)
    fig.line(52, 178, W - 52, 178, "#a9bdcd", 1.6)
    fig.line(W / 2, 205, W / 2, 1110)
    for (task, (num, title, subtitle, _, target)), x in zip(PANELS.items(), (52, 788)):
        radar = data["radars"][task]
        fig.text(x, 226, num, 27, "#235b8c", 700)
        fig.text(x + 66, 226, title, 29, INK, 700)
        fig.text(x + 296, 225, subtitle, 22, MUTED, 450)
        description = (
            "MuJoCo 仿真  ·  4 组，每模型每组 12 局"
            if task == "assembly"
            else "3 件实物回放  ·  3 组，每模型每组 36 局"
        )
        fig.text(x, 262, ("" if complete else "计划  ·  ") + description, 20, MUTED)
        fig.chart(x + 340, 508, radar)
        fig.table(x, radar, task, counts[task])
    fig.line(52, 1121, W - 52, 1121, "#a9bdcd", 1.6)
    notes = [
        "A 为固定读数，B 为主动检测。偏移组首次在指定工位进行线性区按压时，读数增加 0.06 mm。未触发偏移的工单仍计入。",
        "D9 按需触摸考察是否根据宽度决定检测。未触摸也计为安全。处置正确只看安装或退件，合规通过还要求压深达标且操作合规。",
        "D10 按实物身份核对位置。最弱样品取 B 组三件签样中最低的命中率。重复组合共享同一批实物。",
        "置信分 = 100 × (1 − 平均 Brier 分数)，仅统计有概率的提交。D9 预测合规通过，D10 预测位置命中。",
    ]
    for i, note in enumerate(notes):
        fig.text(52, 1156 + 34 * i, note, 20, MUTED, 400)
    fig.parts.append("</svg>")
    return "\n".join(fig.parts)


def main():
    from playwright.sync_api import sync_playwright

    data = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
    raw = render(data)
    ElementTree.fromstring(raw)
    svg = OUT / "radar.svg"
    svg.write_text(raw, encoding="utf-8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome", headless=True, args=["--disable-background-networking"]
        )
        page = browser.new_page(
            viewport={"width": W, "height": H}, device_scale_factor=2, offline=True
        )
        page.goto(svg.as_uri())
        page.evaluate("document.fonts.ready")
        errors = page.evaluate("""() => {
           const boxes=[...document.querySelectorAll("text")].map(t=>({label:t.textContent,...t.getBoundingClientRect().toJSON()}));
           let problems=[];
           for (let i=0;i<boxes.length;i++){
             const a=boxes[i];
             if(a.left<0 || a.top<0 || a.right>innerWidth || a.bottom>innerHeight)problems.push(a.label);
             for(const b of boxes.slice(i+1)){
               if(Math.min(a.right,b.right)>Math.max(a.left,b.left)+1 &&
                  Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+2)problems.push([a.label,b.label]);
             }
           }
           return problems;
        }""")
        page.screenshot(path=str(OUT / "radar.png"))
        browser.close()
    if errors:
        raise ValueError(errors)
    print(f"{W * 2} × {H * 2}, text bounds verified")


if __name__ == "__main__":
    main()
