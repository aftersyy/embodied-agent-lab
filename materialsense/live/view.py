"""One MuJoCo scene, dual cameras, a public decision panel and synchronized video."""

import time

import glfw
import imageio_ffmpeg
import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw

from controls import PHASE, font
from live.match import LIMIT, SLOTS

W, H = 1376, 832
SIDE = 902
HEAD = 70
SH = 532
FPS = 20
INK = "#102f34"
MUTED = "#536c74"
NIGHT = "#0c272e"
GREEN = "#00765f"
MINT = "#69edc0"
OCHRE = "#ffbd73"
EDGE = "#d4e2e0"
WHITE = "#ffffff"
SOFT = "#ebf1ef"


def label(d, x, y, s, sz=16, color=INK, kind="zh", anchor="lm"):
    d.text((x, y), str(s), font=font(sz, kind), anchor=anchor, fill=color)


def wrap(d, x, y, text, w, sz, dy, maxlines, color, kind="zh"):
    style = font(sz, kind)
    strings = []
    line = ""
    for c in text:
        if style.getlength(line + c) > w:
            strings.append(line)
            line = ""
        line += c
    strings.append(line)
    for i, line in enumerate(strings[:maxlines]):
        if i + 1 == maxlines and len(strings) > maxlines:
            line = line[:-1] + "…"
        label(d, x, y + dy * i, line, sz, color, kind)


def fmt(x, places=2):
    if x is None:
        return "—"
    return f"{x:.{places}f}"


def stamp(s):
    return f"{int(s) // 60:02d}:{int(s) % 60:02d}"


def step_title(entry):
    if entry["type"] == "submit":
        return "提交 " + ("无合格样" if entry["sample"] == "NONE" else entry["sample"])
    return ("滑动 " if entry["tool"] == "slide" else "按压 ") + entry["sample"]


class View:
    def __init__(self, trial, dry=False):
        self.trial = trial
        self.dry = dry
        self.b = trial.bench
        self.m = self.b.m
        self.rows = []
        self.current = None
        self.decisions = []
        self.measurements = []
        self.stage = "connect"
        self.seconds = 0
        self.captured = False
        self.frame_count = 0
        self.room = None
        self.finger = None
        self.last_img = None
        self.pause = False
        self.enc = None
        self.err = ""
        self.active = ""
        self.balance = LIMIT
        if not glfw.init():
            raise RuntimeError("OpenGL needs a desktop session")
        x, y, ww, hh = glfw.get_monitor_workarea(glfw.get_primary_monitor())
        scale = min((ww - 36) / W, (hh - 65) / H, 1)
        glfw.window_hint(glfw.RESIZABLE, glfw.FALSE)
        glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
        glfw.window_hint(glfw.SAMPLES, 0)
        self.win = glfw.create_window(
            round(W * scale),
            round(H * scale),
            "材料签样匹配    |    Codex    ×    GPT-6.3 Astra    ·    MuJoCo 实时仿真",
            None,
            None,
        )
        if not self.win:
            raise RuntimeError("Unable to create viewer")
        glfw.make_context_current(self.win)
        glfw.swap_interval(0)
        glfw.set_window_pos(
            self.win, x + round((ww - W * scale) / 2), y + round((hh - H * scale) / 2)
        )
        self.ctx = mj.MjrContext(self.m, mj.mjtFontScale.mjFONTSCALE_150)
        self.scene = mj.MjvScene(self.m, maxgeom=2000)
        self.opt = mj.MjvOption()
        self.opt.geomgroup[3:] = 0
        self.cam = mj.MjvCamera()
        mj.mjv_defaultFreeCamera(self.m, self.cam)
        self.cam.distance, self.cam.azimuth, self.cam.elevation = 1.35, 112, -22
        self.cam.lookat[:] = (0.287, 0, 0.322)
        self.closeup = mj.MjvCamera()
        mj.mjv_defaultFreeCamera(self.m, self.closeup)
        self.closeup.distance, self.closeup.azimuth, self.closeup.elevation = (
            0.408,
            119,
            -24,
        )
        self.draw_cameras()
        if not dry:
            glfw.show_window(self.win)
            glfw.focus_window(self.win)
        glfw.poll_events()

    def open_movie(self):
        self.enc = imageio_ffmpeg.write_frames(
            str(self.trial.path / "session.mp4"),
            (W, H),
            fps=FPS,
            codec="libx264",
            pix_fmt_out="yuv420p",
            quality=7,
            macro_block_size=1,
            output_params=[
                "-preset",
                "veryfast",
                "-movflags",
                "+faststart",
                "-threads",
                "3",
            ],
        )
        self.enc.send(None)
        self.frame_count = 0

    def draw_cameras(self):
        for s in SLOTS:
            self.m.geom_matid[self.m.geom("seat_" + s).id] = self.m.mat(
                "cyan" if s == self.active else "tray"
            ).id
        mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_OFFSCREEN, self.ctx)
        self.room = self.cam_image(self.cam, SIDE, SH)
        self.finger = None
        if self.active and self.stage == "motion":
            self.closeup.lookat[:] = self.b.d.site("tip_index").xpos + [0, 0, 0.044]
            self.finger = self.cam_image(self.closeup, 266, 182)

    def cam_image(self, cam, w, h):
        mj.mjv_updateScene(
            self.m, self.b.d, self.opt, None, cam, mj.mjtCatBit.mjCAT_ALL, self.scene
        )
        self.scene.flags[mj.mjtRndFlag.mjRND_FOG] = 0
        rect = mj.MjrRect(0, 0, w, h)
        mj.mjr_render(rect, self.scene, self.ctx)
        raw = np.empty((h, w, 3), dtype=np.uint8)
        mj.mjr_readPixels(raw, None, rect, self.ctx)
        return Image.fromarray(raw[::-1])

    def poll(self):
        glfw.poll_events()
        if (
            glfw.window_should_close(self.win)
            or glfw.get_key(self.win, glfw.KEY_ESCAPE) == glfw.PRESS
        ):
            raise InterruptedError("Window closed")

    def present(self, img):
        mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_WINDOW, self.ctx)
        width, height = glfw.get_framebuffer_size(self.win)
        if width > 0 and height > 0:
            image = (
                img
                if (width, height) == (W, H)
                else img.resize((width, height), Image.Resampling.NEAREST)
            )
            raw = np.ascontiguousarray(np.asarray(image)[::-1])
            mj.mjr_drawPixels(
                raw.ravel(), None, mj.MjrRect(0, 0, width, height), self.ctx
            )
            if (
                self.dry
                and not self.captured
                and self.rows
                and self.rows[-1].stage == "slide"
            ):
                out = np.empty((height, width, 3), dtype=np.uint8)
                mj.mjr_readPixels(out, None, mj.MjrRect(0, 0, width, height), self.ctx)
                Image.fromarray(out[::-1]).resize((W, H)).save(
                    self.trial.path / "framebuffer.png"
                )
                self.captured = True
            glfw.swap_buffers(self.win)
        self.poll()

    def panel(self, d, seconds):
        x = SIDE + 24
        r = W - 24
        d.rectangle((SIDE, HEAD, W, H), fill="#f4f8f7")
        label(d, x, 104, "本局探索预算", 18, INK, "strong")
        label(d, r, 104, f"剩余 {self.balance} / {LIMIT} 点", 18, GREEN, "strong", "rm")
        for i in range(LIMIT):
            d.rounded_rectangle(
                (x + 30.7 * i, 130, x + 30.7 * i + 25.9, 138),
                3,
                fill=GREEN if i < self.balance else EDGE,
            )
        label(d, x, 162, "按压 1 点　·　滑动 3 点（含按压）　·　观察免费", 14, MUTED)
        d.line((x, 184, r, 184), fill=EDGE)
        label(d, x, 211, "测量记录", 18, INK, "strong")
        label(d, r, 211, "食指　1.5 N", 14, MUTED, "zh", "rm")
        xs = [x + 37, x + 150, x + 234, x + 320, r - 5]
        for i, txt in enumerate(["试样", "位移 mm", "法向 N", "切向 N", "力比"]):
            label(d, xs[i], 248, txt, 14, MUTED, "zh", "rm")
        measured = {s: {} for s in SLOTS}
        for rec in self.measurements:
            if rec["status"] == "measured":
                measured[rec["sample"]].update(rec)
        for i, s in enumerate(SLOTS):
            y = 281 + 39 * i
            if s == self.active or (
                self.stage == "done" and s == self.trial.result["correct_answer"]
            ):
                d.rounded_rectangle((x - 5, y - 17, r + 4, y + 17), 6, fill="#ccefe1")
            elif i == 0:
                d.rounded_rectangle((x - 5, y - 17, r + 4, y + 17), 6, fill="#dfeae8")
            else:
                d.line((x, y + 19, r, y + 19), fill=EDGE)
            label(d, x + 15, y, s, 17, INK, "en", "mm")
            if i == 0:
                label(d, x + 31, y, "签样", 12, GREEN, "strong")
            row = measured[s]
            for j, key in enumerate(
                ["compression_mm", "normal_N", "tangent_N", "ratio"], 1
            ):
                label(
                    d,
                    xs[j],
                    y,
                    fmt(row.get(key), 4 if j == 4 else 2),
                    16,
                    (GREEN if j == 4 else INK) if key in row else "#899d9a",
                    "num",
                    "rm",
                )
        label(d, x, 509, "位移差 ≤ 0.10 mm　 且　 力比差 ≤ 0.04", 15, GREEN, "strong")
        label(d, x, 533, "法向与切向读数取自滑动段，力比为切向力 / 法向力。", 13, MUTED)
        d.line((x, 554, r, 554), fill=EDGE)
        label(d, x, 581, "动作时间线", 18, INK, "strong")
        label(d, r, 581, "最近 7 步", 13, MUTED, "zh", "rm")
        for j, item in enumerate(self.decisions[-7:]):
            y = 614 + j * 30
            col = GREEN if item is self.current else MUTED
            label(d, x, y, stamp(item["s"]), 13, col, "num")
            label(d, x + 65, y, step_title(item), 15, col, "strong")
            row = next(
                (t for t in self.measurements if t["step"] == item.get("step")), None
            )
            if item["type"] == "submit":
                desc = "已封存"
            elif row is None:
                desc = "正在执行"
            elif row["status"] != "measured":
                desc = "接触异常"
            else:
                desc = fmt(row["compression_mm"]) + " mm"
                if "ratio" in row:
                    desc += "   ·   力比 " + fmt(row["ratio"], 4)
            label(d, r, y, desc, 14, col, "zh", "rm")

    def camera_overlay(self, img, d):
        d.rounded_rectangle((17, HEAD + 17, 235, HEAD + 51), 9, fill=NIGHT)
        text = "Panda   /   Shadow Hand"
        label(d, 126, HEAD + 34, text, 15, MINT, "en", "mm")
        if self.finger is not None:
            x, y = SIDE - 286, HEAD + 18
            d.rounded_rectangle((x - 3, y - 3, x + 269, y + 184), 5, fill=WHITE)
            img.paste(self.finger, (x, y))
            d.rectangle((x, y + 153, x + 265, y + 181), fill=NIGHT)
            label(d, x + 12, y + 167, "指尖近景", 14, WHITE, "strong")
            label(d, x + 251, y + 167, f"试样  {self.active}", 14, MINT, "strong", "rm")
        if self.rows and self.stage == "motion":
            row = self.rows[-1]
            d.rounded_rectangle(
                (17, HEAD + SH - 54, SIDE - 17, HEAD + SH - 14), 8, fill=NIGHT
            )
            label(d, 33, HEAD + SH - 33, PHASE[row.stage], 16, MINT, "strong")
            for j, (name, val, suffix) in enumerate(
                [
                    ("法向", row.normal_N, "N"),
                    ("切向", row.tangent_N, "N"),
                    ("位移", row.travel_mm, "mm"),
                ]
            ):
                xx = 185 + j * 196
                label(d, xx, HEAD + SH - 33, name, 14, "#bdd5d8")
                label(
                    d,
                    xx + 52,
                    HEAD + SH - 33,
                    f"{max(0, val):.2f} {suffix}",
                    16,
                    WHITE,
                    "num",
                )
            label(
                d,
                SIDE - 33,
                HEAD + SH - 33,
                f"{row.time_s:.2f} s",
                14,
                MINT,
                "num",
                "rm",
            )

    def compose(self):
        img = Image.new("RGB", (W, H), NIGHT)
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, W, HEAD), fill=WHITE)
        d.rounded_rectangle((22, 15, 62, 55), 10, fill=NIGHT)
        for j, h in enumerate([8, 15, 24, 15, 8]):
            d.rounded_rectangle(
                (29 + 6 * j, 35 - h / 2, 32 + 6 * j, 35 + h / 2), 1, fill=MINT
            )
        label(d, 79, 35, "材料签样匹配", 24, INK, "strong")
        label(d, 271, 36, "TACTILE LAB", 14, GREEN, "en")
        d.line((397, 21, 397, 50), fill=EDGE, width=2)
        label(
            d, 423, 35, "uni-robot-agent   /   Codex   /   GPT-6.3 Astra", 18, INK, "en"
        )
        label(d, 854, 35, "MAX", 13, GREEN, "en")
        seconds = self.trial.clock()
        line = {
            "connect": "连接 Codex",
            "start": "即将开始",
            "think": "等待模型决策",
            "motion": "仿真执行中",
            "sealed": "已提交",
            "audit": "独立复核中",
            "done": "本局已结束",
            "failed": "已中止",
        }[self.stage]
        if self.dry:
            line = "设备自检"
        d.ellipse(
            (W - 303, 30, W - 293, 40),
            fill=GREEN if self.stage not in {"connect", "failed"} else "#d07d2d",
        )
        label(d, W - 279, 35, line, 16, GREEN, "strong")
        label(d, W - 26, 35, stamp(seconds), 20, INK, "num", "rm")
        img.paste(self.room, (0, HEAD))
        self.camera_overlay(img, d)
        self.panel(d, seconds)
        base = HEAD + SH
        item = self.current
        if self.stage == "done":
            grade = self.trial.result
            title = (
                ("匹配正确" if grade["correct"] else "本次未命中")
                + "   ·   模型提交 "
                + grade["submitted"]
            )
            tag = "独立复核"
            reason = item["intent"]
            foot = f"正确结论 {grade['correct_answer']}　·　探索消耗 {grade['spent']} / 14 点　·　实际触探 {grade['actions']} 次"
        elif self.stage == "failed":
            title, tag, reason, foot = (
                "本局已中止",
                "状态",
                "未完成有效验样。请查看运行日志。",
                "未生成替代答案",
            )
        elif item:
            tag = (
                "模型提交"
                if item["type"] == "submit"
                else f"模型动作　{item['step']:02d}"
            )
            title = step_title(item)
            reason = item["intent"]
            foot = "本次操作完成后将回传实测数据"
            if self.stage == "think" and self.measurements:
                row = self.measurements[-1]
                foot = (
                    f"已回传 {row['sample']}　·　位移 "
                    + fmt(row.get("compression_mm"))
                    + " mm"
                )
                if "ratio" in row:
                    foot += "　·　力比 " + fmt(row["ratio"], 4)
            if self.stage in {"audit", "sealed"}:
                foot = "已封存答案，判分数据对模型不可见。"
        else:
            tag = "验样任务"
            title = "找出能替代签样 A 的试样"
            reason = "比较 B 至 F 的支承位移和滑动阻力。两项都符合才可选用，没有合格品则提交 NONE。"
            foot = "等待模型发出第一条动作指令"
            if self.stage == "start":
                foot = f"{self.seconds} 秒后开始　·　签样 A 将先做滑动测量"
        label(d, 27, base + 32, tag, 16, MINT, "strong")
        label(d, 169, base + 32, title, 21, WHITE, "strong")
        label(d, SIDE - 25, base + 32, "MuJoCo   /   200 Hz", 14, "#a2c4c7", "en", "rm")
        wrap(d, 27, base + 80, reason, SIDE - 60, 19, 28, 3, WHITE)
        d.line((26, H - 62, SIDE - 26, H - 62), fill="#31505a")
        label(d, 27, H - 31, foot, 16, OCHRE, "strong")
        label(d, SIDE - 25, H - 31, "Esc  关闭", 14, "#afc5c8", "zh", "rm")
        return img

    def render(self, redraw=False):
        if redraw:
            self.draw_cameras()
        img = self.compose()
        self.present(img)
        self.last_img = img
        if self.enc is not None:
            target = (
                self.frame_count + 1 if self.dry else int(self.trial.clock() * FPS) + 1
            )
            if self.frame_count < target:
                raw = img.tobytes()
                while self.frame_count < target:
                    self.enc.send(raw)
                    self.frame_count += 1
        return img

    def hold(self, sec):
        end = time.monotonic() + sec
        while True:
            self.render()
            if self.dry or time.monotonic() >= end:
                break
            time.sleep(0.09)

    def motion(self, decision, action):
        self.current = decision
        self.decisions.append(decision)
        self.active = action.sample
        self.balance = decision["remaining"]
        self.rows = []
        self.stage = "motion"
        self.render(True)
        self.hold(0.65)
        gen = self.b.run(action)
        start = time.monotonic()
        complete = False
        saved = False
        while not complete:
            # Integrate every 5 ms tick, only decimate frames sent to the screen.
            block = (
                30
                if self.dry
                else min(
                    22,
                    max(10, round((time.monotonic() - start) / 0.005) - len(self.rows)),
                )
            )
            for _ in range(block):
                row = next(gen, None)
                if row is None:
                    complete = True
                    break
                self.rows.append(row)
            self.render(True)
            if not saved and self.rows[-1].stage == (
                "slide" if action.mode == "slide" else "hold"
            ):
                self.last_img.save(
                    self.trial.path / f"step-{decision['step']:02d}.jpg", quality=92
                )
                saved = True
            if not self.dry:
                time.sleep(max(0, start + len(self.rows) * 0.005 - time.monotonic()))
        return self.rows

    def close(self):
        if self.enc is not None:
            self.enc.close()
            self.enc = None
        self.ctx.free()
        glfw.destroy_window(self.win)
        glfw.terminate()
