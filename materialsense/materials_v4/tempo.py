"""Track C: sampled force feedback during D7 lift, deterministic MuJoCo clock."""

from __future__ import annotations

import csv
import gzip
import itertools
import json
import math
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from statistics import mean, median

import mujoco
import numpy as np

from bench import smooth
from materials_v2.motion import PRESETS, Arm, act
from materials_v2.spec import make
from materials_v3.carry import CASES, digest, table

DEST = Path(__file__).resolve().parents[1] / "output/benchmark/v4/tempo"
# The offset ramps up, then either persists or decays back to zero.
FAULTS = {
    "clean": (None, None),
    "early": (280, None),
    "early_return": (280, 680),
    "late": (480, None),
    "late_return": (480, 880),
}
MODES = {
    "none": "无指力",
    "close": "仅闭指",
    "first": "首次调整后遮蔽",
    "stream0": "连续 0 ms",
    "stream20": "连续 20 ms",
    "stream40": "连续 40 ms",
    "stream80": "连续 80 ms",
}
PERIOD, END = 20, 1200
TASK = (
    "机械臂已称重并夹稳。抬升中可能出现未知时刻的夹距漂移，可能持续，也可能自行回弹。"
    "每次调用 advance 推进 20 ms，至 1200 ms 后自动搬运、释放和撤回。"
    "以双指均值跟踪 target_N，任一指超出 cap_N 将停机。delta_mm 为额外开口变化，"
    "可取 -1（收紧）、0（维持）、1（放松）。每次非零调整需120 ms执行，执行期间或剩余不足120 ms仅可维持，"
    "累计额外开口限于±1 mm。sample_ms 是读数生成时刻，缺少读数时不代表零力。"
    "成功要求全程无停机且稳定送达。"
)
TOOLS = {
    "advance": {
        "description": "设定下一控制周期的夹距调整量，自动推进仿真。",
        "input_schema": {
            "type": "object",
            "properties": {"delta_mm": {"type": "integer", "enum": [-1, 0, 1]}},
            "required": ["delta_mm"],
            "additionalProperties": False,
        },
    }
}


def ramp(t, start, duration):
    if start is None or t <= start:
        return 0.0
    return smooth(min(1.0, (t - start) / duration))


class TempoEnv:
    """Pass only opening() and step() results to the policy. assess() is private."""

    def __init__(self, key="D7-01", fault="early_return", mode="stream0"):
        if key not in CASES or fault not in FAULTS or mode not in MODES:
            raise ValueError("unknown condition")
        self.key, self.fault, self.mode = key, fault, mode
        self._on, self._off = FAULTS[fault]
        self._lag = int(mode[6:]) if mode.startswith("stream") else None
        self._a = a = Arm(make()[key])
        if not math.isclose(a.m.opt.timestep, 0.001):
            raise RuntimeError("Expected 1 ms solver step")
        self._origin = a.d.time
        mass = self._move([0, 0, -40, 0, 42, 980])["mass_g"]
        lower = mass * 0.00981 / (2 * a.c["objects"]["A"]["mu"])
        self._target = next(
            p for p in PRESETS.values() if p >= lower + 0.35 and p + 0.4 <= a.c["cap"]
        )
        self._w = 24 - self._target / 0.76
        self._move([0, 0, 0, 0, self._w, 750])
        if a.halted:
            raise RuntimeError("setup failed")
        self._hash = digest(
            [a.d.qpos.tolist(), a.d.qvel.tolist(), a.d.ctrl.tolist(), a.d.time]
        )
        self._t = 0
        self._history = {0: self._read()}
        self._changes = []
        self._ticks = []
        self._steps = []
        self._done = False
        self._terminal = None
        self._opening = {
            "task": TASK,
            "tools": deepcopy(TOOLS),
            "feedback": MODES[mode],
            "target_N": self._target,
            "cap_N": a.c["cap"],
            "observation": self._observe(),
        }

    def _move(self, *path):
        return act(self._a, "L3", {"path": list(path)})

    def _read(self):
        return [round(float(v), 4) for v in self._a.d.sensordata[:2]]

    def opening(self):
        return deepcopy(self._opening)

    def _observe(self):
        t = self._t
        remain = max(0, self._changes[-1][0] + 120 - t) if self._changes else 0
        obs = {
            "status": "running",
            "time_ms": t,
            "busy_ms": remain,
            "offset_mm": sum(x[1] for x in self._changes),
        }
        stamp = None
        if t == 0 and self.mode != "none":
            stamp = 0
        elif self.mode == "first" and not self._changes:
            stamp = t
        elif self._lag is not None and t > self._lag:
            stamp = t - self._lag
        if stamp is not None:
            obs.update(sample_ms=stamp, fingers_N=self._history[stamp].copy())
        return obs

    def _finish(self, invalid=False):
        a = self._a
        if invalid:
            result = {"status": "invalid", "reason": "指令格式或夹距约束不合法"}
        elif a.halted:
            result = {"status": "safety_stop", "reason": a.halted}
        elif not a.lifted:
            result = {"status": "failed", "reason": "未共同提起"}
        else:
            x, y = a.c["goal"]
            w = float(a.pose[4])
            r = self._move(
                [x, y, 0, 0, w, 1100],
                [0, 0, -29, 0, w, 1050],
                [0, 0, 0, 0, 42, 720],
                [0, 0, 37, 0, 42, 940],
            )
            if a.halted:
                result = {"status": "safety_stop", "reason": a.halted}
            elif r["status"] == "delivered":
                result = {"status": "delivered", "reason": "稳定送达"}
            else:
                result = {"status": "failed", "reason": "未稳定释放到目标区"}
        self._done = True
        self._terminal = {**result, "time_ms": self._t, "done": True}
        return deepcopy(self._terminal)

    def step(self, name, args):
        if self._done:
            return {"status": "closed", "done": True}
        obs = self._observe()
        valid = (
            name == "advance"
            and type(args) is dict
            and set(args) == {"delta_mm"}
            and type(args["delta_mm"]) is int
            and args["delta_mm"] in (-1, 0, 1)
        )
        d = args["delta_mm"] if valid else None
        if (
            not valid
            or (d and (obs["busy_ms"] or self._t + 120 > END))
            or abs(obs["offset_mm"] + d) > 1
        ):
            reply = self._finish(invalid=True)
        else:
            if d:
                self._changes.append((self._t, d))
            a = self._a
            for _ in range(PERIOD // 5):
                t = self._t + 5
                bias = ramp(t, self._on, 200) - ramp(t, self._off, 200)
                applied = sum(v * ramp(t, t0, 120) for t0, v in self._changes)
                z = 30 * ramp(t, 0, 1000)
                r = a.tick(np.array([0, 0, z, 0, self._w + bias + applied]), "lift")
                if r is not None:
                    self._t = t
                    self._ticks.append(
                        {
                            "t_ms": t,
                            "drift_mm": round(bias, 6),
                            "servo_offset_mm": round(applied, 6),
                            "F1_N": round(float(r["F"]), 6),
                            "F2_N": round(float(r["F2"]), 6),
                            "peak_N": round(float(r["peak"]), 6),
                            "obj_z_mm": round(float(r["obj_z"]), 6),
                        }
                    )
                if a.halted:
                    break
            if self._t % PERIOD == 0:
                self._history[self._t] = self._read()
            reply = self._finish() if a.halted or self._t >= END else self._observe()
        self._steps.append(
            {"observation": obs, "delta_mm": d, "reply": deepcopy(reply)}
        )
        return reply

    def _event(self, start, end, direction):
        """Count executed segments only. Recovery is maintained force after a corrective command."""
        empty = {
            "injected": False,
            "trigger_ms": None,
            "response_ms": None,
            "recovered_ms": None,
        }
        if start is None or self._t <= start:
            return empty
        out = {**empty, "injected": True}
        # No interpolation of controller calls after a safety stop.
        times = [t for t in self._history if start < t < end]
        trigger = next(
            (
                t
                for t in times
                if (mean(self._history[t]) - self._target) * direction
                > (0.18 if direction < 0 else 0.14)
            ),
            None,
        )
        if trigger is None:
            return out
        out["trigger_ms"] = trigger
        response = next(
            (t for t, v in self._changes if trigger <= t < end and v == direction), None
        )
        if response is None:
            return out
        out["response_ms"] = response - trigger
        count = 0
        for t in times:
            if t <= response:
                continue
            vals = self._history[t]
            count = (
                count + 1
                if min(vals) > 0.15 and abs(mean(vals) - self._target) <= 0.12
                else 0
            )
            if count >= 4:
                out["recovered_ms"] = t - trigger
                break
        return out

    def assess(self):
        if not self._done:
            raise RuntimeError("episode still active")
        a = self._a
        m = {
            "id": f"{self.key}-{self.fault}-{self.mode}",
            "key": self.key,
            "fault": self.fault,
            "mode": self.mode,
            "age_ms": self._lag,
            "initial": self._hash,
            "opening": digest(self._opening),
            "success": self._terminal["status"] == "delivered",
            "reason": self._terminal["reason"],
            "stopped": bool(a.halted),
            "peak_N": round(a.peak, 6),
            "cap_N": a.c["cap"],
            "margin_N": round(a.c["cap"] - a.peak, 6),
            "error_mm": round(math.dist(a.part()[:2], a.c["goal"]), 4),
            "lift_window_ms": self._t,
            "sim_ms": round(1000 * (a.d.time - self._origin)),
            "calls": len(self._steps),
            "adjustments": len(self._changes),
            "readings": sum("sample_ms" in s["observation"] for s in self._steps),
        }
        for tag, ev in [
            ("loose", self._event(self._on, self._off or END + 1, -1)),
            ("return", self._event(self._off, END + 1, 1)),
        ]:
            m.update({tag + "_" + k: v for k, v in ev.items()})
        return m


def reference(opening, step):
    """Same deterministic policy across all conditions, no access to labels."""
    target = opening["target_N"]
    obs = opening["observation"]
    last = None
    while not obs.get("done"):
        d = 0
        if (
            "sample_ms" in obs
            and obs["time_ms"] + 120 <= END
            and (last is None or obs["sample_ms"] >= last + 240)
        ):
            diff = mean(obs["fingers_N"]) - target
            if diff < -0.18 and obs["offset_mm"] == 0:
                d = -1
            elif diff > 0.14 and obs["offset_mm"] == -1:
                d = 1
        if d:
            last = obs["time_ms"]
        obs = step("advance", {"delta_mm": d})
    return obs


def trial(params):
    env = TempoEnv(*params)
    start = env.opening()
    reference(start, env.step)
    return {
        "start": start,
        "steps": env._steps,
        "metrics": env.assess(),
        "ticks": env._ticks,
    }


def aggregate(group):
    r = {
        "n": len(group),
        "success": sum(m["success"] for m in group),
        "stops": sum(m["stopped"] for m in group),
        "median_peak_N": round(median(m["peak_N"] for m in group), 4),
        "min_margin_N": min(m["margin_N"] for m in group),
        "median_readings": median(m["readings"] for m in group),
        "any_adjustment": sum(m["adjustments"] > 0 for m in group),
    }
    for tag in ("loose", "return"):
        s = [m for m in group if m[tag + "_injected"]]
        triggers = [m for m in s if m[tag + "_trigger_ms"] is not None]
        res = [
            m[tag + "_response_ms"]
            for m in triggers
            if m[tag + "_response_ms"] is not None
        ]
        rec = [
            m[tag + "_recovered_ms"]
            for m in triggers
            if m[tag + "_recovered_ms"] is not None
        ]
        r[tag] = {
            "injected": len(s),
            "triggered": len(triggers),
            "responded": len(res),
            "recovered": len(rec),
            "median_response_ms": median(res) if res else None,
            "median_recovery_ms": median(rec) if rec else None,
        }
    return r


def run(out=DEST):
    out.mkdir(parents=True, exist_ok=True)
    params = list(itertools.product(CASES, FAULTS, MODES))
    with ProcessPoolExecutor(max_workers=4) as pool:
        episodes = list(pool.map(trial, params))
    data = {e["metrics"]["id"]: e for e in episodes}
    rows = [e["metrics"] for e in episodes]
    step_rows = []
    with gzip.open(out / "lift.csv.gz", "wt", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["id", *episodes[0]["ticks"][0]])
        writer.writeheader()
        for name, e in data.items():
            for tick in e.pop("ticks"):
                writer.writerow({"id": name, **tick})
            for x in e["steps"]:
                o = x["observation"]
                step_rows.append(
                    {
                        "id": name,
                        "time_ms": o["time_ms"],
                        "sample_ms": o.get("sample_ms"),
                        "F1_N": o.get("fingers_N", [None, None])[0],
                        "F2_N": o.get("fingers_N", [None, None])[1],
                        "offset_mm": o["offset_mm"],
                        "busy_ms": o["busy_ms"],
                        "delta_mm": x["delta_mm"],
                        "status": x["reply"]["status"],
                        "reason": x["reply"].get("reason", ""),
                    }
                )
    for key in CASES:
        subset = [r for r in rows if r["key"] == key]
        assert len({r["initial"] for r in subset}) == 1
        for mode in MODES:
            assert len({r["opening"] for r in subset if r["mode"] == mode}) == 1
    result = []
    for mode, label in MODES.items():
        items = [r for r in rows if r["mode"] == mode]
        result.append(
            dict(
                mode=mode,
                label=label,
                **{
                    name: aggregate([r for r in items if r["fault"] in conditions])
                    for name, conditions in [
                        ("clean", ["clean"]),
                        ("persistent", ["early", "late"]),
                        ("rebound", ["early_return", "late_return"]),
                        ("disturbed", set(FAULTS) - {"clean"}),
                    ]
                },
            )
        )
    summary = {
        "scope": "Track C · MuJoCo D7 限时夹距调节，规则控制器标定，无模型调用",
        "mujoco": mujoco.__version__,
        "cases": len(CASES),
        "episodes": len(rows),
        "step_count": len(step_rows),
        "period_ms": PERIOD,
        "window_ms": END,
        "rows": result,
    }
    table(out / "episodes.csv", rows)
    table(out / "steps.csv", step_rows)
    table(
        out / "example.csv",
        [
            s
            for s in step_rows
            if s["id"]
            in (
                "D7-01-early_return-first",
                "D7-01-early_return-stream0",
                "D7-01-early_return-stream40",
            )
        ],
    )
    (out / "episodes.json").write_text(json.dumps(data, ensure_ascii=False))
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    report = run()
    for row in report["rows"]:
        print(
            row["label"],
            row["clean"]["success"],
            row["persistent"]["success"],
            row["rebound"]["success"],
            row["disturbed"],
        )
