"""Export standalone, data-backed paired radars. Use system python with local Playwright."""

import json
import math
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "output/benchmark/d5-goals"
INK = "#152f3a"
GRAY = "#526c78"
MODELS = [
    ("astra", "GPT", "#2459b5", ""),
    ("kimi", "Kimi", "#b15114", "11 7"),
    ("deepseek", "DeepSeek", "#007667", "2 6"),
]
AXES = [
    ("first_method_ok", "首测选对"),
    ("first_reading_valid", "首测有效"),
    ("second_method_ok", "次测选对 *"),
    ("first_and_second_ok", "连续选对"),
    ("evidence_unique", "证据唯一"),
    ("passed", "合规通过"),
]
W, H = 1520, 1042


def render(rows, lev=None, preview=False):
    wanted = 12 if lev else 36
    b = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="#f1f5f6"/><g font-family="PingFang SC,Hiragino Sans GB,sans-serif" fill="{INK}">'
    ]

    def txt(x, y, t, sz=20, color=INK, a="start", weight=400):
        b.append(
            f'<text x="{x}" y="{y}" text-anchor="{a}" fill="{color}" font-weight="{weight}" font-size="{sz}">{escape(str(t))}</text>'
        )

    def line(x, y, x2, y2, col, w=1, dash=""):
        b.append(
            f'<line x1="{x}" y1="{y}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="{w}" stroke-dasharray="{dash or "none"}" stroke-linecap="round"/>'
        )

    def poly(pts, col, w, fill="none", alpha=1, dash=""):
        p = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        b.append(
            f'<polygon points="{p}" stroke="{col}" stroke-width="{w}" stroke-dasharray="{dash or "none"}" stroke-linejoin="round" fill="{fill}" fill-opacity="{alpha}" />'
        )

    def marker(i, x, y, col):
        if not i:
            b.append(
                f'<circle cx="{x}" cy="{y}" r="9" fill="white" stroke="{col}" stroke-width="3.5"/>'
            )
        elif i == 1:
            b.append(
                f'<rect x="{x - 5.5}" y="{y - 5.5}" width="11" height="11" stroke="{col}" stroke-width="2.6" fill="white"/>'
            )
        else:
            poly([(x, y - 4.8), (x + 4.8, y), (x, y + 4.8), (x - 4.8, y)], col, 1, col)

    txt(
        53,
        46,
        "MaterialSense   /   D5     " + (lev or "L1–L3 汇总"),
        19,
        "#007667",
        weight=650,
    )
    txt(50, 97, "模型能否选对第一步，并根据触觉反馈调整下一步？", 36, weight=650)
    for i, (_, name, col, dash) in enumerate(MODELS):
        x = 977 + i * 157
        line(x, 80, x + 43, 80, col, 3.4, dash)
        marker(i, x + 21.5, 80, col)
        txt(x + 56, 87, name, 20, col, weight=650)
    if preview:
        txt(1464, 45, "运行中 · 非最终结果", 18, "#a54c13", "end", 600)
    for j, variant in enumerate(["old", "new"]):
        x0 = 40 + j * 733
        b.append(
            f'<rect x="{x0}" y="128" width="707" height="809" rx="18" fill="white" stroke="#d8e3e7"/>'
        )
        txt(
            x0 + 30,
            174,
            ["旧版    提供检测方法提示", "新版    自主选择检测方法"][j],
            26,
            weight=650,
        )
        txt(
            x0 + 675,
            172,
            f"双步题   {wanted} 组 / 模型" if not preview else "双步题   仅已交卷",
            17,
            GRAY,
            "end",
        )
        cx = x0 + 353.5
        cy = 411
        r = 179

        def point(i, v, cx=cx, cy=cy, r=r):
            a = i * math.pi / 3
            return cx + math.sin(a) * v * r, cy - math.cos(a) * v * r

        for k in (1, 0.75, 0.5, 0.25):
            poly(
                [point(i, k) for i in range(6)],
                "#c7d6da",
                1.25,
                "#f5f8fa" if k in (1, 0.5) else "#ffffff",
            )
            txt(
                cx + (36 if k == 1 else 15),
                cy - r * k + 5,
                f"{round(100 * k)}",
                14,
                "#78919a",
            )
        for i, (_, label) in enumerate(AXES):
            line(cx, cy, *point(i, 1), "#c7d6da", 1.25)
            x, y = point(i, 1)
            txt(
                x + (-23 if i > 3 else 23 if i in (1, 2) else 0),
                y + (-17 if i == 0 else 33 if i == 3 else 7),
                label,
                20,
                INK,
                "middle" if i % 3 == 0 else "end" if i > 3 else "start",
                550,
            )
        b.append(
            f'<rect x="{x0 + 24}" y="649" width="659" height="38" rx="6" fill="#f1f5f7"/>'
        )
        txt(x0 + 41, 675, "命中 / 适用组数", 18, GRAY, weight=600)
        lines = []
        for idx, (f, name, col, dash) in enumerate(MODELS):
            usable = [
                s
                for s in rows
                if s["variant"] == variant
                and s["budget"] == 2
                and s["family"] == f
                and (not lev or s["level"] == lev)
            ]
            if not preview:
                assert len(usable) == wanted
            vals = []
            for k, _ in AXES:
                ns = [q[k] for q in usable if q[k] is not None]
                vals.append((sum(ns), len(ns)))
            if all(n for a, n in vals):
                pts = [point(i, a / n) for i, (a, n) in enumerate(vals)]
                poly(pts, col, 4.2 - idx * 0.5, col, 0.042, dash)
                lines.append((idx, pts, col))
            x = x0 + 286 + idx * 160
            txt(x, 675, name, 18, col, "middle", 650)
            for i, (a, n) in enumerate(vals):
                y = 713 + 38 * i
                if idx == 0:
                    txt(x0 + 41, y, AXES[i][1], 18, INK)
                    if i < 5:
                        line(x0 + 27, y + 11, x0 + 680, y + 11, "#e7eef0")
                txt(
                    x,
                    y,
                    f"{a}/{n}   {a / n:.1%}" if n else "—",
                    17.5,
                    col,
                    "middle",
                    550,
                )
        for idx, pts, col in lines:
            for x, y in pts:
                marker(idx, x, y, col)
    txt(
        50,
        978,
        "* 次测选对只统计首测方法正确且读数有效的任务。连续选对以全部双步题为分母，还要求第二个动作适合当前分支。",
        19,
        INK,
    )
    txt(
        50,
        1012,
        "各轴为 0–100%。只比较首次尝试。两版的候选表、样品与标定反馈也有变化，差值不能单独归因于取消方法提示。",
        18,
        GRAY,
    )
    b.append("</g></svg>")
    return "".join(b)


def main(preview=False):
    rows = [json.loads(t) for t in (OUT / "events.jsonl").read_text().splitlines()]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport={"width": W, "height": H}, device_scale_factor=1.25
        )
        for level in (None, "L1", "L2", "L3"):
            stem = (
                "radar"
                + ("-" + level if level else "")
                + ("-preview" if preview else "")
            )
            svg = render(rows, level, preview)
            (OUT / (stem + ".svg")).write_text(svg)
            page.set_content(
                '<html><head><meta charset="UTF-8"></head><body style="margin:0">'
                + svg
                + "</body></html>"
            )
            page.screenshot(path=OUT / (stem + ".png"))
        browser.close()


if __name__ == "__main__":
    import sys

    main("--preview" in sys.argv)
