"""Piecewise Cartesian trajectories from the evaluated model. No auto-lift, targeting or force servo."""

import json
import math

import mujoco as mj
import numpy as np

from bench import smooth
from build_scene import SAMPLES, initial_q
from levels.motion import Station, numbers
from material_bench.grade import grade

ORIGIN = np.array([505.0, 0.0, 89.5])
CENTERS = {s: np.array(v) * 1000 - ORIGIN[:2] for s, v in SAMPLES.items()}


class Controller(Station):
    def prepare(self, c):
        super().prepare(c)
        self.base = self.start_R.copy().reshape(3, 3)
        self.pose = np.array([0.0, 0.0, 25.0, 0.0, 8.0])
        self.yaw = 0
        self.reference = self.command(self.pose)
        self.d.qpos[:] = initial_q(self.m, self.reference)
        self.d.ctrl[:] = self.reference
        mj.mj_forward(self.m, self.d)
        self.halted = False
        self.prior = []

    def command(self, p):
        # Rotate around Z and accommodate the requested Shadow Hand knuckle angle.
        self.yaw = p[3]
        yaw, ff = np.deg2rad(p[3:])
        R = np.array(
            [
                [math.cos(yaw), -math.sin(yaw), 0],
                [math.sin(yaw), math.cos(yaw), 0],
                [0, 0, 1],
            ]
        )
        self.start_R = (R @ self.base).ravel()
        offset = R @ (
            self.tip_offset
            + np.array([0, 0.096 * math.sin(ff), 0.096 * (1 - math.cos(ff))])
        )
        arm = self.ik((ORIGIN + p[:3]) / 1000 - offset)
        hand = self.hand.copy()
        hand[8] = ff
        return np.r_[arm, hand]

    def nearest(self):
        xy = self.d.site_xpos[self.tip, :2] * 1000 - ORIGIN[:2]
        return min(CENTERS, key=lambda s: np.sum((CENTERS[s] - xy) ** 2))

    def advance(self, segments, emit):
        chunks = []
        for j, seg in enumerate(segments):
            dx, dy, dz, yaw, ff, ms = seg
            start = self.pose.copy()
            goal = start + [dx, dy, dz, yaw, ff - start[4]]
            n = round(ms / 5)
            # Limit excessive transit speeds while preserving requested geometry.
            n = max(
                n,
                math.ceil(math.hypot(dx, dy) / 1.35),
                math.ceil(abs(dz) / 0.25),
                math.ceil(abs(ff - start[4]) / 0.18),
            )
            chunk = []
            for i in range(1, n + 1):
                p = start + (goal - start) * smooth(i / n)
                try:
                    self.reference = self.command(p)
                except RuntimeError:
                    self.halted = True
                    return chunks, "超出机械臂可达空间"
                self.pose = p
                self.select_slot(self.nearest())
                row = self._tick("path" + str(j + 1))
                emit(row)
                chunk.append(row)
                if row.peak_N > 3.6 or row.other_contacts:
                    self.halted = True
                    return chunks, "非目标接触或过载"
            chunks.append(chunk)
        return chunks, None

    def execute(self, name, a, emit):
        if self.halted:
            return {"status": "safety_stop", "reason": "本局已停机"}
        path = a["path"]
        mode = a["read"]
        q = self.pose.copy()
        for dx, dy, dz, dyaw, ff, ms in path:
            q[:4] += np.array([dx, dy, dz, dyaw])
            if not (
                abs(q[0]) <= 154.001
                and abs(q[1]) <= 93.001
                and -5.001 <= q[2] <= 50.001
                and abs(q[3]) <= 10.001
                and -5 <= ff <= 12
                and 80 <= ms <= 1600
            ):
                return {
                    "status": "invalid",
                    "reason": "超过位置、角度或时长上限",
                    "command": numbers(self.pose),
                }
        chunks, err = self.advance(path, emit)
        state = self.state()
        state.update(
            command=numbers(self.pose),
            actual_xyz_mm=numbers(self.d.site_xpos[self.tip] * 1000 - ORIGIN),
        )
        if err:
            return dict(status="safety_stop", reason=err, state=state)
        prev = self.prior + [r for seq in chunks[:-1] for r in seq]
        last = chunks[-1]
        self.prior = (prev + last)[-80:]
        state["Fn_N"] = round(float(np.mean([r.normal_N for r in last[-14:]])), 4)
        out = dict(status="adjust", state=state)
        if mode == "state":
            out["status"] = "state"
            return out
        if (mode == "slide" and self.c["family"] in ("predict", "sort", "vision")) or (
            mode == "press"
            and self.c["family"] not in ("match", "predict", "sort", "vision")
        ):
            return dict(status="invalid", reason="该任务不允许此采样模式", state=state)

        def fail(reason):
            return dict(**out, reason=reason)

        def at(seq, field):
            return np.array([getattr(r, field) for r in seq])

        stable = (prev if mode == "slide" else self.prior)[-30:]
        if len(stable) < 30 or any(
            np.ptp(at(stable, key)) > 0.32
            for key in ("tip_x_mm", "tip_y_mm", "tip_z_mm")
        ):
            return fail("需在采样前静止接触至少150毫秒")
        held = np.mean(at(stable, "normal_N"))
        if (
            held < 0.1
            or np.min(at(stable, "low_N")) < 0.05
            or np.ptp(at(stable, "normal_N")) > 0.16
        ):
            return fail("接触未稳或未触及表面")
        delta = (
            np.array([np.mean(at(stable, "tip_x_mm")), np.mean(at(stable, "tip_y_mm"))])
            - ORIGIN[:2]
        )

        def distance(site):
            s, f, y = self.c["sites"][site]
            return np.linalg.norm(delta - CENTERS[s] - [0, y]) + abs(f - held)

        site = min(self.c["sites"], key=distance)
        slot, target, y0 = self.c["sites"][site]
        xy = delta - CENTERS[slot]
        if abs(xy[0]) > 34 or abs(xy[1] - y0) > (
            7 if self.c["family"] == "locate" else 29
        ):
            return fail("触点不在允许区域")
        result = dict(
            site=site,
            mode=mode,
            hold_N=round(float(held), 4),
            compression_mm=round(float(np.mean(at(stable, "travel_mm"))), 4),
        )
        if abs(held - target) > 0.20:
            return fail(f"静态实测 {held:.4f} N 不在工况窗内。调整 Z 后再采样")
        if mode == "slide":
            if len(last) < 80:
                return fail("滑动段少于400毫秒")
            x = at(last, "tip_x_mm") - ORIGIN[0] - CENTERS[slot][0]
            y = at(last, "tip_y_mm") - ORIGIN[1] - CENTERS[slot][1]
            dist = np.hypot(x[-1] - xy[0], y[-1] - xy[1])
            if (
                not 4 <= dist <= 22
                or max(abs(x)) > 38
                or max(abs(y - y0)) > (7 if self.c["family"] == "locate" else 31)
            ):
                return fail("实际滑程或滑测区域未达要求")
            central = last[round(len(last) * 0.46) : round(len(last) * 0.73)]
            fn = at(central, "normal_N")
            if np.mean(fn) < 0.45 or np.mean(fn > 0.1) < 0.75 or np.max(fn) > 3.15:
                return fail("滑动段接触中断或超出力窗")
            result.update(
                normal_N=round(float(np.mean(fn)), 4),
                tangent_N=round(float(np.mean(at(central, "tangent_N"))), 4),
                actual_slide_mm=round(float(dist), 3),
            )
        return dict(status="measured", state=state, **result)


def tools(c):
    return {
        "drive": (
            "执行1–7个连续位姿段，在末尾读一次。path 每行严格为六个数字 [dx_mm,dy_mm,dz_mm,dyaw_deg,食指FFJ3绝对角度deg,毫秒]。read 为 state、press 或 slide。",
            {
                "path": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 7,
                    "items": {
                        "type": "array",
                        "minItems": 6,
                        "maxItems": 6,
                        "items": {"type": "number", "minimum": -400, "maximum": 1600},
                    },
                },
                "read": {"type": "string", "enum": ["state", "press", "slide"]},
            },
        )
    }


def prompt(c):
    modes = (
        "press"
        if c["family"] in ("sort", "predict", "vision")
        else "press 或 slide"
        if c["family"] == "match"
        else "slide"
    )
    table = {
        k: {"x_mm": round(CENTERS[s][0]), "y_mm": round(CENTERS[s][1] + y), "N": f}
        for k, (s, f, y) in c["sites"].items()
    }
    return (
        c["task"]
        + "\n"
        + (
            "直接控制食指轨迹。以下为允许触点中心与目标静态力，x、y单位mm，Z=0为刚好触料，向下为负。"
            + json.dumps(table, ensure_ascii=False)
            + f"。有效采样只允许 {modes}。预算 {c['budget']} 点，press 1、slide 3（含静态），缺测花点。最多20次工具调用，留一次提交。"
            "drive 没有自动移位、力控制或复位。初始指令位姿 command=[0,0,25,0,8]，每行前四项相对上一指令累加，食指FFJ3角绝对指定，姿态延续到下次。可自行伸直或弯曲。"
            "边界 |x|≤154、|y|≤93、-5≤z≤50、|yaw|≤10°、食指角-5至12°，每行80至1600毫秒，速度过大时仿真自动拉长。"
            "跨工位应先竖直抬高，再水平移到目标上空，再下压。靠近接触面时减速，超过3.6N或碰撞将停机。"
            "测量前静止接触≥150ms，可用零位移行保持约350ms。静态力须达目标±0.20N。材料未知，可从Z约-1.5mm试探，参考末尾实测Fn_N按近似线性关系修正深度。"
            "read=state 只取姿态和力，免费。press 取末尾静止段。slide 必须先保持静止，最后一行水平滑动，实移4至22mm且≥400ms（指尖可能滞后，注意不要出界。滑动中段平均力≥0.45N且至少75%帧有接触）。"
            "静态触点在中心±(34,29)mm内，轨迹题全程y距轨迹中心≤7mm。"
            "adjust表示只反馈状态、未有效采样，不花点，可按当前command修正。只有 measured 算有效证据。位移读数未归一化，按近似过原点线性关系换算至目标力再比较。"
            "observe 免费查记录。每步反馈腕图、关节和触力。越界或预算外调用判失败。safety_stop 后不能继续驱动，立即提交已有最佳判断。"
        )
    )


def price(name, args):
    return {"press": 1, "slide": 3, "state": 0}[args["read"]]


def assess(c, ref, steps):
    normalized = []
    for s in steps:
        o = s["reply"]
        normalized.append(
            {**s, "tool": o["mode"], "args": dict(site=o["site"])}
            if o["status"] == "measured"
            else s
        )
    g = grade(c, ref, normalized)
    g["unsafe"] = any(s["reply"]["status"] == "safety_stop" for s in steps)
    g["corrections"] = sum(s["reply"]["status"] == "adjust" for s in steps)
    return g
