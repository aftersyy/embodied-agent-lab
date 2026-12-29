"""L2 task-space exploration with freely parameterized contact and closed-loop force."""

import json
import math

import numpy as np

from bench import FRAME
from build_scene import RADII, SAMPLES, Z
from levels.motion import Station, numbers
from material_bench.grade import grade
from material_bench.spec import COST


def tools(c):
    def num(a, b):
        return dict(type="number", minimum=a, maximum=b)

    common = dict(
        site={"type": "string", "enum": list(c["sites"])},
        x_mm=num(-16, 16),
        y_mm=num(-26, 26),
        force_N=num(1, 2),
        duration_s=num(0.45, 1.2),
    )
    result = {}
    if "press" in c["modes"]:
        result["press"] = (
            "在试样中心相对偏移 (x_mm,y_mm) 以指定力按压并保持 duration_s 秒，1点。",
            common,
        )
    if "slide" in c["modes"]:
        result["slide"] = (
            "先按压，再从相对偏移点沿 angle_deg 滑动 duration_s 秒，3点。返回保持读数和滑动段两向力。",
            dict(**common, speed_mm_s=num(6, 24), angle_deg=num(-180, 180)),
        )
    return result


def prompt(c):
    fixed = c["family"] in ("predict", "friction")
    force = (
        "必须按表中载荷测量。"
        if fixed
        else "可选 1–2 N。比较位移时用相同载荷，签样阈值按 1.5 N 评价，必要时按位移与力成正比换算。"
    )
    return (
        c["task"]
        + "\n"
        + force
        + (
            "工位表每项为 [试样,标准载荷N,轨迹中心y偏移mm]。"
            + json.dumps(c["sites"], ensure_ascii=False)
            + "。按压/滑动起点 x_mm、y_mm 都相对试样中心。可调整 x、y、载荷、时长、滑速和方向。轨迹题相应 y 全程应在轨迹中心±6 mm 内。"
            "0°沿+x，90°沿+y。滑动长度=速度×时长，需 5–14 mm，终点 |x|≤32、|y|≤30 mm。"
            f"操作预算 {c['budget']} 点，按压1点、滑动3点（含保持位移），每次动作返回腕图、接触状态、测量和分段读数。"
            "触点保留到下一指令时才自动抬起并移位。observe 查询历史、submit 提交免费。任务以有效测量为准，越界调用判本次未通过。"
        )
    )


def price(name, args):
    return COST[name]


def assess(c, ref, steps):
    g = grade(c, ref, steps)
    g["unsafe"] = any(s["reply"]["status"] == "safety_stop" for s in steps)
    return g


class Controller(Station):
    def prepare(self, c):
        super().prepare(c)
        self.hover = None
        self.last_force = None

    def execute(self, name, a, emit):
        site = a["site"]
        slot, nominal, y0 = self.c["sites"][site]
        x, y, f, seconds = [a[k] for k in ("x_mm", "y_mm", "force_N", "duration_s")]
        sliding = name == "slide"
        phi = math.radians(a.get("angle_deg", 0))
        length = a.get("speed_mm_s", 0) * seconds
        delta = np.array([math.cos(phi), math.sin(phi), 0]) * length
        if (
            (sliding and not 5 - 1e-6 <= length <= 14 + 1e-6)
            or abs(x + delta[0]) > 32.0001
            or abs(y + delta[1]) > 30.0001
        ):
            return dict(status="invalid", reason="滑动距离或终点越界")
        if (
            self.c["family"] == "locate"
            and max(abs(y - y0), abs(y + delta[1] - y0)) > 6.0001
        ):
            return dict(status="invalid", reason="轨迹超出对应测量区")
        if self.c["family"] in ("predict", "friction") and abs(f - nominal) > 0.0001:
            return dict(status="invalid", reason="该任务要求表中固定载荷")
        if (
            self.c["family"] in ("sort", "vision")
            and self.last_force is not None
            and abs(f - self.last_force) > 0.0001
        ):
            return dict(status="invalid", reason="同一比较组要求使用同载荷")
        self.last_force = f
        unsafe = False

        def push(row, snapshot=False):
            nonlocal unsafe
            unsafe |= bool(row.other_contacts or row.peak_N > 3.3)
            emit(row, snapshot)

        if self.hover is not None:
            for row in self._move(self.hover, 0.55, "lift"):
                push(row)
        self.select_slot(slot)
        position = (
            np.array([*SAMPLES[slot], Z + RADII["index"]])
            + np.array([x, y, 0]) / 1000
            - self.tip_offset
        )
        try:
            hover = np.r_[self.ik(position + [0, 0, 0.056]), self.hand]
            lower = np.r_[self.ik(position + [0, 0, 0.0008]), self.hand]
            self.hover = np.r_[
                self.ik(position + delta / 1000 + [0, 0, 0.056]), self.hand
            ]
        except RuntimeError:
            return dict(status="safety_stop", reason="工作空间边界")
        for row in self._move(hover, 1.05, "approach"):
            push(row)
        for row in self._move(lower, 0.52, "lower"):
            push(row)
        depth = -0.0008
        last = 0.0
        data = {}
        stages = [("press", 0.52), ("hold", 0.52 if sliding else seconds)]
        if sliding:
            stages.append(("slide", seconds))
        try:
            for stage, duration in stages:
                records = []
                n = round(duration / FRAME)
                for i in range(n):
                    depth = np.clip(
                        depth + np.clip(0.014 * (f - last), -0.013, 0.013) * FRAME,
                        -0.001,
                        0.009,
                    )
                    dx = delta * (i + 1) / n / 1000 if stage == "slide" else 0
                    self.reference[:7] = self.ik(position + dx - [0, 0, depth])
                    row = self._tick(stage)
                    push(row)
                    last = row.normal_N
                    records.append(row)
                data[stage] = records
        except RuntimeError:
            return dict(status="safety_stop", reason="工作空间边界")
        if unsafe:
            return dict(status="safety_stop", reason="意外接触或过载")
        hold = data["hold"][-50:]

        def avg(rows, key):
            return round(float(np.mean([getattr(r, key) for r in rows])), 4)

        obs = dict(
            status="measured",
            site=site,
            mode=name,
            hold_N=avg(hold, "normal_N"),
            compression_mm=avg(hold, "travel_mm"),
            state=self.state(),
        )
        seq = data[stages[-1][0]]
        obs["profile"] = {
            "fields": ["time_s", "Fn_N", "displacement_mm"],
            "sample": [
                numbers([r.time_s, r.normal_N, r.travel_mm])
                for r in seq[:: max(1, len(seq) // 5)]
            ],
        }
        if abs(obs["hold_N"] - f) > 0.055 or min(r.low_N for r in hold) < 0.8 * f:
            obs["status"] = "out_of_spec"
        if sliding:
            motion = data["slide"]
            segment = motion[len(motion) // 2 : -5]
            travel = math.hypot(
                motion[-1].tip_x_mm - motion[0].tip_x_mm,
                motion[-1].tip_y_mm - motion[0].tip_y_mm,
            )
            obs.update(
                normal_N=avg(segment, "normal_N"),
                tangent_N=avg(segment, "tangent_N"),
                actual_slide_mm=round(travel, 3),
            )
            if travel < 3.5 or min(r.low_N for r in segment) < 0.75 * f:
                obs["status"] = "out_of_spec"
        return obs
