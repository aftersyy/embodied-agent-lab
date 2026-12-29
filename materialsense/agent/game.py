"""Trusted evaluator. Only the explicit responses from call() may cross to a player."""

import json
import secrets
from pathlib import Path
from threading import Lock

import numpy as np

from bench import FINGERS, SAMPLES, Action, Workbench, report
from build_scene import STANDARDS

SLOTS = list(SAMPLES)
LOADS = [1, 1.5, 2]
COST = {"press": 1, "slide": 3}
BUDGET = 12
TASK = (
    "六块试样中有两块在相同载荷下压缩量最大且近似相同。"
    "找出这两块中匀速滑动时切向阻力更大的一块。"
    "相同载荷下压缩量相差不超过 0.05 mm 视为相同。"
    "可自行选择手指、法向载荷、试样、动作与次序，可复测、提前提交。"
    "只有一次提交机会。每次动作完成后机械臂回到初始姿态。"
)
ARGS = {
    "observe": {},
    "press": {"sample": SLOTS, "finger": list(FINGERS), "force_N": LOADS},
    "slide": {"sample": SLOTS, "finger": list(FINGERS), "force_N": LOADS},
    "submit": {"sample": SLOTS},
}
HELP = {
    "observe": "查看任务、剩余预算和自己的测量历史。免费，不改变试样。",
    "press": "花 1 点。单指按压，返回保持阶段实测法向力与支承压缩量，结束后抬指。",
    "slide": "花 3 点。按压并滑动，返回保持阶段读数、滑动段法向和切向力及指尖横移量。",
    "submit": "免费。提交一个试样编号并封存本局，不返回对错。",
}


def new_order():
    return secrets.SystemRandom().sample(range(len(STANDARDS)), len(STANDARDS))


def store(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


class Episode:
    """One physical layout, one budget, one submission. No agent-supplied file paths."""

    def __init__(self, folder: Path, order=None):
        self.folder = folder
        self.order = new_order() if order is None else list(order)
        if (
            len(self.order) != len(SLOTS)
            or not all(type(i) is int for i in self.order)
            or sorted(self.order) != list(range(len(SLOTS)))
        ):
            raise ValueError("Invalid private trial layout")
        # Exclusive directory creation also prevents an MCP restart silently refilling this run.
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.bench = Workbench()
        props = {}
        for slot, i in zip(SLOTS, self.order, strict=True):
            k, mu = STANDARDS[i]
            props[slot] = (k, mu)
            self.bench.m.joint("travel_" + slot).stiffness[0] = k
            self.bench.m.geom("face_" + slot).friction[0] = mu
        self.answer = min(SLOTS, key=lambda s: (props[s][0], -props[s][1]))
        self.left = BUDGET
        self.history = []
        self.done = False
        self.lock = Lock()
        self.calls = 0
        store(folder / "private.json", {"order": self.order, "answer": self.answer})

    def call(self, name, args):
        with self.lock:
            self.calls += 1
            if self.done:
                return {"status": "closed"}
            if self.calls > 32:
                self.done = True
                return {"status": "call_limit"}
            schema = ARGS.get(name)
            valid = (
                schema is not None
                and type(args) is dict
                and args.keys() == schema.keys()
                and all(
                    type(args[key]) in ((float, int) if key == "force_N" else (str,))
                    and args[key] in values
                    for key, values in schema.items()
                )
            )
            if not valid:
                return {"status": "invalid_action", "remaining": self.left}
            if name == "observe":
                return {
                    "task": TASK,
                    "slots": SLOTS.copy(),
                    "fingers": list(FINGERS),
                    "loads_N": LOADS.copy(),
                    "cost": COST.copy(),
                    "remaining": self.left,
                    "measurements": [dict(x) for x in self.history],
                }
            if name == "submit":
                self.done = True
                store(
                    self.folder / "grade.json",
                    {
                        "submitted": args["sample"],
                        "correct": args["sample"] == self.answer,
                        "spent": BUDGET - self.left,
                        "measurements": len(self.history),
                        "calls": self.calls,
                    },
                )
                return {
                    "status": "sealed",
                    "submitted": args["sample"],
                    "remaining": self.left,
                }
            if self.left < COST[name]:
                return {"status": "over_budget", "remaining": self.left}
            self.left -= COST[name]
            action = Action(args["sample"], args["finger"], name, args["force_N"])
            rows = list(self.bench.run(action))
            result = report(action, rows)
            # No model coefficients, file names, validation scores, solver states or ratios.
            measurement = {"step": len(self.history) + 1, "action": name, **args}
            if (
                result["other_contacts"]
                or result["min_reading_N"] < 0.8 * action.force
                or not all(
                    np.isfinite(x)
                    for x in (
                        result["press_N"],
                        result["compression_mm"],
                        result["normal_N"],
                        result["tangent_N"],
                        result["slide_mm"],
                    )
                )
            ):
                measurement["status"] = "unreliable_contact"
            else:
                measurement.update(
                    status="measured",
                    hold_N=round(result["press_N"], 2),
                    compression_mm=round(result["compression_mm"], 2),
                )
                if name == "slide":
                    measurement.update(
                        slide_normal_N=round(result["normal_N"], 2),
                        slide_tangent_N=round(result["tangent_N"], 2),
                        slide_mm=round(float(result["slide_mm"]), 2),
                    )
            self.history.append(measurement.copy())
            store(self.folder / "observations.json", self.history)
            return {**measurement, "remaining": self.left}
