"""Small native-window control surfaces. Coordinates in points, y measured downward."""

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from bench import SAMPLES

DARK = "#102631"
INK = "#152f3d"
MUTED = "#607582"
ACCENT = "#00766e"
MINT = "#55e0be"
GOLD = "#ffb774"
LIGHT = "#f7fafb"
EDGE = "#d8e2e5"
HINT = "#a3bac3"
NAMES = {
    "index": "食指",
    "middle": "中指",
    "ring": "无名指",
    "little": "小指",
    "thumb": "拇指",
}
PHASE = {
    "approach": "移动就位",
    "lower": "下降",
    "press": "加压",
    "hold": "保持压力",
    "slide": "横向滑动",
    "lift": "抬起",
    "return": "返回",
    "ready": "已就绪",
}
FONT = Path("/System/Library/Fonts")


@lru_cache(maxsize=100)
def font(size, kind):
    files = {
        "zh": ("STHeiti Light.ttc", 1),
        "strong": ("STHeiti Medium.ttc", 1),
        "num": ("Menlo.ttc", 0),
        "en": ("HelveticaNeue.ttc", 1),
    }
    name, index = files[kind]
    return ImageFont.truetype(str(FONT / name), size, index=index)


class Panel:
    def __init__(self, rect, bg, hits, scale):
        self.x, self.y, self.w, self.h = rect
        self.s = scale
        self.hits = hits
        self.im = Image.new("RGB", (round(self.w * scale), round(self.h * scale)), bg)
        self.draw = ImageDraw.Draw(self.im)

    def at(self, *xy):
        return tuple(round(v * self.s) for v in xy)

    def box(self, x, y, w, h, fill, r=0, edge=None):
        self.draw.rounded_rectangle(
            self.at(x, y, x + w, y + h),
            round(r * self.s),
            fill=fill,
            outline=edge,
            width=max(1, round(self.s)),
        )

    def label(self, x, y, s, size=15, color=INK, kind="zh", anchor="lm"):
        self.draw.text(
            self.at(x, y),
            str(s),
            fill=color,
            font=font(round(size * self.s), kind),
            anchor=anchor,
        )

    def line(self, points, color, width=1):
        self.draw.line(
            [self.at(x, y) for x, y in points],
            fill=color,
            width=max(1, round(width * self.s)),
            joint="curve",
        )

    def select(self, group, values, labels, active, x, y, w, h=36, gap=5):
        bw = (w - gap * (len(values) - 1)) / len(values)
        for i, (val, label) in enumerate(zip(values, labels)):
            left = x + i * (bw + gap)
            yes = val == active
            self.box(
                left, y, bw, h, ACCENT if yes else "#eef3f5", 7, None if yes else EDGE
            )
            kind = "en" if label.isascii() else "strong" if yes else "zh"
            self.label(
                left + bw * 0.5,
                y + h / 2,
                label,
                15,
                "white" if yes else INK,
                kind,
                "mm",
            )
            self.hit(left, y, bw, h, group, val)

    def hit(self, x, y, w, h, key, value=None):
        self.hits.append((self.x + x, self.y + y, w, h, key, value))

    def pixels(self):
        return np.ascontiguousarray(np.asarray(self.im)[::-1])


def header(app, p):
    p.box(22, 15, 35, 35, INK, 9)
    for k, h in enumerate([6, 13, 21, 13, 6]):
        p.box(28 + 5 * k, 33 - h / 2, 2.6, h, MINT, 1.3)
    p.label(71, 33, "触觉探索实验台", 21, INK, "strong")
    p.label(246, 34, "TACTILE LAB", 12, ACCENT, "en")
    p.box(354, 22, 1, 22, EDGE)
    p.label(374, 34, "Panda  ·  Shadow Hand", 15, MUTED, "en")
    p.select(
        "view", [0, 1, 2], ["全景", "指尖", "俯视"], app.view, p.w - 411, 15, 218, 35
    )
    p.box(p.w - 169, 24, 1, 18, EDGE)
    p.box(p.w - 145, 29, 8, 8, ACCENT, 4)
    p.label(p.w - 124, 34, "MuJoCo  3.3.7", 14, INK, "en")


def settings(app, p):
    p.label(22, 26, "实验设置", 17, INK, "strong")
    hint = (
        "运行中已锁定参数"
        if app.busy
        else "拖动旋转   ·   滚轮缩放   ·   空格运行或暂停"
    )
    p.label(p.w - 25, 26, hint, 13, MUTED, "zh", "rm")
    divider = round(p.w * 0.568)
    for row, name in enumerate(["试样", "手指"]):
        p.label(23, 68 + row * 49, name, 15, MUTED)
    p.select(
        "sample", list(SAMPLES), list(SAMPLES), app.action.sample, 73, 50, divider - 99
    )
    fingers = ["thumb", "index", "middle", "ring", "little"]
    p.select(
        "finger",
        fingers,
        [NAMES[k] for k in fingers],
        app.action.finger,
        73,
        99,
        divider - 99,
    )
    p.box(divider, 51, 1, 84, EDGE)
    p.label(divider + 25, 68, "载荷", 15, MUTED)
    p.label(divider + 25, 117, "动作", 15, MUTED)
    p.select(
        "force",
        [1.0, 1.5, 2.0],
        ["1.0 N", "1.5 N", "2.0 N"],
        app.action.force,
        divider + 74,
        50,
        p.w - divider - 98,
    )
    p.select(
        "mode",
        ["press", "slide"],
        ["按压", "按压并滑动"],
        app.action.mode,
        divider + 74,
        99,
        p.w - divider - 98,
    )


def instruments(app, p):
    rows = app.rows
    f = rows[-1] if rows else None
    r = app.result
    act = app.action
    stage = (
        ("已完成" if app.hidden else "已保存")
        if r
        else ("已暂停" if app.paused else PHASE[f.stage] if f else "就绪")
    )
    w = p.w
    p.label(25, 35, "本轮均值" if r else "传感器监测", 20, LIGHT, "strong")
    p.label(w - 25, 36, stage, 15, MINT, "strong", "rm")
    p.label(
        25,
        71,
        f"试样 {act.sample}   /   {NAMES[act.finger]}   /   {act.force:.1f} N",
        15,
        HINT,
    )
    t = f.time_s if f else 0
    p.label(w - 25, 71, f"{t:4.2f} s", 14, HINT, "num", "rm")
    p.box(25, 96, w - 50, 1, "#304751")
    vals = [f.normal_N, f.tangent_N, f.travel_mm] if f else [0] * 3
    if r:
        vals = [r["normal_N"], r["tangent_N"], r["compression_mm"]]
    for i, (label, unit, color) in enumerate(
        [("法向力", "N", MINT), ("切向力", "N", GOLD), ("压缩量", "mm", LIGHT)]
    ):
        x = 25 + i * (w - 42) / 3
        p.label(x, 125, label + "  " + unit, 14, HINT)
        p.label(x, 157, f"{max(0, vals[i]):.2f}", 26, color, "num")
    # Graph with fixed axes so different runs can be compared visually.
    gx, gw = 51, w - 77
    bottom = 309
    for j in range(4):
        y = bottom - 34 * j
        p.line([(gx, y), (w - 26, y)], "#314b55")
        p.label(37, y, str(j), 11, HINT, "num", "rm")
    for j in range(6):
        p.label(gx + gw * j / 5.1, bottom + 17, str(j) + "s", 11, HINT, "num", "mm")
    if len(rows) > 1:
        data = rows[::2] + [rows[-1]]
        for key, color in [("tangent_N", GOLD), ("normal_N", MINT)]:
            p.line(
                [
                    (gx + gw * r.time_s / 5.1, bottom - 34 * min(3, getattr(r, key)))
                    for r in data
                ],
                color,
                2,
            )
    p.label(25, 370, "五指法向力", 16, LIGHT, "strong")
    p.label(w - 25, 370, "实时  /  N", 13, HINT, "zh", "rm")
    for i, key in enumerate(["thumb", "index", "middle", "ring", "little"]):
        y = 406 + i * 33
        v = float(getattr(f, key + "_N")) if f else 0.0
        active = act.finger == key
        p.label(25, y, NAMES[key], 14, MINT if active else HINT)
        p.box(86, y - 3, w - 178, 6, "#344e59", 3)
        if v > 0.001:
            p.box(86, y - 3, min(v / 3, 1) * (w - 178), 6, MINT, 3)
        p.label(w - 25, y, f"{v:.2f}", 14, LIGHT if active else HINT, "num", "rm")
    p.box(25, 572, w - 50, 1, "#304751")
    msg = "实测均值已保存至 output/runs" if r else "每轮结束自动保存 CSV 与 JSON"
    if r and app.hidden:
        msg = "本轮已完成   ·   显示稳态均值"
    if app.paused:
        msg = "保持当前物理状态，点击继续"
    if app.busy and not app.paused:
        msg = "实时读数   ·   控制频率 200 Hz"
    p.label(25, 602, msg, 14, HINT)
    y = p.h - 82
    p.box(25, y, w - 135, 52, MINT, 9)
    title = (
        ("继续实验" if app.paused else "暂停实验")
        if app.busy
        else ("再次运行" if r else "开始实验")
    )
    p.label(25 + (w - 135) / 2, y + 26, title, 18, DARK, "strong", "mm")
    p.hit(25, y, w - 135, 52, "run")
    p.box(w - 98, y, 73, 52, "#25434f", 9)
    p.label(w - 61, y + 26, "复位", 16, LIGHT, "zh", "mm")
    p.hit(w - 98, y, 73, 52, "reset")
