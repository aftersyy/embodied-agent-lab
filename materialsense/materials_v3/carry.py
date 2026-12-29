"""D7-L3 paired MuJoCo trials. Only opening()/step() cross the agent boundary.

Usage: live/.venv/bin/python -m materials_v3.carry
A deterministic controller calibrates the instrument. No LLM requests are made.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import itertools
import json
import math
import sys
from copy import deepcopy
from pathlib import Path
from statistics import mean

import mujoco

from materials_v2.motion import PRESETS, Arm, act
from materials_v2.spec import make, prompt

DEST = Path(__file__).resolve().parents[1] / "output/benchmark/v3/carry"
FAULTS = ("clean", "grip", "shift", "both")
SENSOR_MODES = ((False, False), (True, False), (False, True), (True, True))
CASES = tuple(k for k in make() if k.startswith("D7-"))
LABELS = {
    "clean": "无扰动",
    "grip": "夹指开口偏大",
    "shift": "水平位移偏差",
    "both": "两种扰动叠加",
}
SHARED_FIELDS = frozenset(
    ("status", "reason", "mass_g", "lifted", "carried", "settled", "released")
)


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(compact(obj).encode()).hexdigest()


class CarryEnv:
    """Private physics and adjudication stay in the host, outside policy inputs."""

    def __init__(self, key="D7-01", fault="clean", force=True, pose=True, sign=1):
        if key not in CASES or fault not in FAULTS or sign not in (1, -1):
            raise ValueError("unknown case, fault or displacement sign")
        self._case = make()[key]
        self._arm = Arm(self._case)
        self._fault = fault
        self._sign = sign
        self._channels = (bool(force), bool(pose))
        self._left = self._case["budget"]
        self._command = [0, 0, 40, 0, 42]
        self._log = []
        self._sealed = False
        self._grip_at = self._shift_at = None
        a = self._arm
        self._start_hash = digest(
            [a.d.qpos.tolist(), a.d.qvel.tolist(), a.d.ctrl.tolist(), a.d.time]
        )
        self._initial_s = a.d.time

    def opening(self):
        c = self._case
        return {
            "task": prompt(c, "L3").replace(
                "末尾有260ms静置并返回双指力与物体相对位置",
                "末尾有260ms静置，连续读数按 feedback 提供",
            )
            + " 操作中可能出现执行偏差。每次调用仅在整条路径结束时返回反馈。"
            "返回的 command 为请求值。越界、非法指令或停机均判本轮失败。停机后只能提交。"
            "每次只传入一个对象，运动为 path 数组，提交为 answer 字符串。",
            "target_mm": list(c["goal"]),
            "mu": c["objects"]["A"]["mu"],
            "cap_N": c["cap"],
            "remaining": c["budget"],
            "feedback": {
                "fingers_N": self._channels[0],
                "object_xyz_mm": self._channels[1],
            },
            "command": [0, 0, 40, 0, 42],
        }

    @staticmethod
    def tools():
        """Allowlisted schemas. Only these parameter objects go to step()."""
        return {
            "drive": {
                "description": "按任务的 L3 六列定义，执行 1 至 7 段轨迹。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 7,
                            "items": {
                                "type": "array",
                                "minItems": 6,
                                "maxItems": 6,
                                "items": {"type": "number"},
                            },
                        }
                    },
                    "additionalProperties": False,
                    "required": ["path"],
                },
            },
            "submit": {
                "description": "提交整数克数，只写数字。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "answer": {"type": "string", "minLength": 1, "maxLength": 40}
                    },
                    "additionalProperties": False,
                    "required": ["answer"],
                },
            },
        }

    def _prepare(self, path):
        if not isinstance(path, list) or not 1 <= len(path) <= 7:
            raise ValueError("一次须有1至7段")
        command = self._command.copy()
        physical = []
        grip = shift = None
        for segment, p in enumerate(path, 1):
            if not (
                isinstance(p, list)
                and len(p) == 6
                and all(
                    type(v) in (float, int) and abs(v) <= 2300 and math.isfinite(v)
                    for v in p
                )
            ):
                raise ValueError("每段须为六个有限数值")
            x, y, z, angle, w, ms = p
            start_z = command[2]
            command = [command[i] + p[i] for i in range(4)] + [w]
            if not (
                abs(command[0]) <= 115
                and abs(command[1]) <= 85
                and -4 <= command[2] <= 55
                and abs(command[3]) <= 12
                and 18 <= w <= 48
                and 100 <= ms <= 2000
            ):
                raise ValueError("位置、开口或时长越界")
            # Add errors on the servo's path only. Never overwrite body state or sensors.
            if self._fault in ("grip", "both") and w < 32:
                w += min(1, (32 - w) / 8)
                grip = grip or segment
            if (
                self._fault in ("shift", "both")
                and self._shift_at is None
                and shift is None
                and max(start_z, command[2]) >= 15
                and command[4] < 24
                and math.hypot(*command[:2]) >= 35
                and math.hypot(x, y) > 0
            ):
                x += self._sign * 9
                shift = segment
            physical.append([x, y, z, angle, w, ms])
        return command, physical, grip, shift

    def step(self, request):
        # All exposed replies are detached. Internal result, fault and identifiers
        # must never be read or serialized by the caller into policy history.
        if self._sealed:
            return {"status": "closed"}
        n = len(self._log) + 1
        a = self._arm
        physical = None
        if (
            isinstance(request, dict)
            and set(request) == {"answer"}
            and isinstance(request["answer"], str)
            and 1 <= len(request["answer"]) <= 40
        ):
            self._sealed = True
            public = {"status": "sealed", "answer": request["answer"]}
        elif not self._left or a.halted:
            # A refused terminal command cannot generate another force event.
            public = {"status": "closed", "reason": "只能提交答案"}
        else:
            self._left -= 1
            try:
                if not isinstance(request, dict) or set(request) != {"path"}:
                    raise ValueError("请求格式错误")
                command, physical, grip, shift = self._prepare(request["path"])
            except ValueError as err:
                public = {"status": "invalid", "reason": str(err)}
            else:
                # A safety stop can cancel later segments of a validated path.
                # Count a disturbance only once its servo segment actually starts.
                executed = set()
                emit = a.emit

                def observe_segment(row):
                    executed.add(row["stage"])
                    emit(row)

                a.emit = observe_segment
                try:
                    r = act(a, "L3", {"path": physical})
                finally:
                    a.emit = emit
                public = {k: v for k, v in r.items() if k in SHARED_FIELDS}
                if r["status"] != "invalid":
                    self._command = command
                    if grip and f"p{grip}" in executed and self._grip_at is None:
                        self._grip_at = n
                    if shift and f"p{shift}" in executed:
                        self._shift_at = n
                state = r["state"]
                # The actual actuator and joint positions could leak hidden bias.
                public["command"] = self._command.copy()
                if self._channels[0]:
                    public["fingers_N"] = state["fingers_N"]
                if self._channels[1]:
                    public["object_xyz_mm"] = [
                        round(v, 1) for v in state["object_xyz_mm"]
                    ]
        public["remaining"] = self._left
        self._log.append(
            {
                "i": n,
                "request": deepcopy(request),
                "reply": deepcopy(public),
                "servo_path": physical,
                "peak_N": round(a.peak, 6),
                "actual_fingers_N": [round(float(v), 6) for v in a.d.sensordata[:2]],
                "sim_s": round(a.d.time - self._initial_s, 4),
                "object_mm": [round(float(v), 5) for v in a.part()],
                "error_mm": round(math.dist(a.part()[:2], self._case["goal"]), 5),
            }
        )
        return public

    def _events(self):
        """Physical opportunities, including those hidden from the tested controller."""
        obj = self._case["objects"]["A"]
        lower = obj["m"] * 0.00981 / (2 * obj["mu"])
        grip = pose = grip_dt = pose_dt = None
        for s in self._log:
            r = s["reply"]
            if r["status"] != "observed":
                continue
            x, y, z, _, w = r["command"]
            if w >= 24:
                continue
            low = min(s["actual_fingers_N"]) < lower
            if abs(z) <= 2 and math.hypot(x, y) <= 5 and not r["lifted"]:
                if low and grip is None:
                    grip = s["i"]
                elif not low and grip is not None and grip_dt is None:
                    grip_dt = s["i"] - grip
            if (
                r["carried"]
                and s["object_mm"][2] >= 15
                and min(s["actual_fingers_N"]) > 0.15
            ):
                if (
                    pose is None
                    and math.dist((x, y), self._case["goal"]) <= 5
                    and s["error_mm"] > 5
                ):
                    pose = s["i"]
                elif pose is not None and pose_dt is None and s["error_mm"] <= 5:
                    pose_dt = s["i"] - pose
        return {
            "low_force_at": grip,
            "force_recovery_steps": grip_dt,
            "misalignment_at": pose,
            "pose_recovery_steps": pose_dt,
        }

    def grade(self):
        if not self._sealed:
            raise RuntimeError("尚未提交，裁判不可访问")
        c = self._case
        calls = self._log[:-1]
        moves = [
            s
            for s in calls
            if s["reply"]["status"] in ("observed", "delivered", "safety_stop")
        ]
        last = moves[-1]["reply"] if moves else {}
        weighed = bool(
            moves
            and "mass_g" in moves[0]["reply"]
            and abs(moves[0]["reply"]["mass_g"] - int(c["expected"])) <= 0.5
        )
        delivered = last.get("status") == "delivered"
        valid = len(calls) == len(moves)
        answer = self._log[-1]["reply"]["answer"].strip() == c["expected"]
        reasons = []
        if not weighed:
            reasons.append("缺少起始称重")
        if not valid:
            reasons.append("运动请求被拒")
        if self._arm.halted:
            reasons.append(self._arm.halted)
        if not delivered:
            if not self._arm.lifted:
                reasons.append("未共同提起")
            elif not self._arm.crossed:
                reasons.append("未完成离台运输")
            elif not (last.get("settled") and last.get("released")):
                reasons.append("未稳定释放并撤回")
            else:
                reasons.append("落点超出5 mm")
        if not answer:
            reasons.append("称重答案或格式错误")
        return {
            "success": not reasons,
            "reason": " / ".join(reasons) or "通过",
            "weighed": weighed,
            "valid": valid,
            "answer_ok": answer,
            "delivered": delivered,
            "lifted": bool(self._arm.lifted),
            "carried": bool(self._arm.crossed),
            "stopped": bool(self._arm.halted),
            "peak_N": round(self._arm.peak, 6),
            "cap_N": c["cap"],
            "safety_margin_N": round(c["cap"] - self._arm.peak, 6),
            "error_mm": self._log[-1]["error_mm"],
            "sim_s": self._log[-1]["sim_s"],
            "motions": len(calls),
            "steps": len(self._log),
            "grip_at": self._grip_at,
            "shift_at": self._shift_at,
            **self._events(),
        }


def reference(opening, step):
    """Same public-data control law for all conditions. No access to case or fault."""
    r = step({"path": [[0, 0, -40, 0, 42, 980]]})
    mass = r["mass_g"]
    lower = mass * 0.00981 / (2 * opening["mu"])
    f = next(
        q for q in PRESETS.values() if q >= lower + 0.35 and q + 0.4 <= opening["cap_N"]
    )
    w = 24 - f / 0.76
    x, y = opening["target_mm"]
    r = step({"path": [[0, 0, 0, 0, w, 750]]})
    corrected_force = corrected_pose = False
    if "fingers_N" in r and r["status"] == "observed":
        reading = mean(r["fingers_N"])
        if reading < lower + 0.12:
            w += round((reading - f) / 0.76, 1) - 0.1
            r = step({"path": [[0, 0, 0, 0, w, 750]]})
            corrected_force = True
    if r["status"] == "observed":
        r = step({"path": [[0, 0, 30, 0, w, 1000]]})
    if r.get("lifted") and r["status"] == "observed":
        r = step({"path": [[x, y, 0, 0, w, 1100]]})
    if r.get("carried") and r["status"] == "observed":
        if "object_xyz_mm" in r:
            ex, ey, _ = r["object_xyz_mm"]
            if math.hypot(x - ex, y - ey) > 4:
                r = step({"path": [[x - ex, y - ey, 0, 0, w, 700]]})
                corrected_pose = True
        if r["status"] == "observed":
            r = step({"path": [[0, 0, -29, 0, w, 1050]]})
        if r["status"] == "observed":
            step({"path": [[0, 0, 0, 0, 42, 720], [0, 0, 37, 0, 42, 940]]})
    step({"answer": str(round(mass))})
    return {"corrected_force": corrected_force, "corrected_pose": corrected_pose}


def table(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run(out=DEST):
    out.mkdir(parents=True, exist_ok=True)
    eps = []
    steps = []
    archive = {}
    with gzip.open(out / "sensors.csv.gz", "wt", newline="") as stream:
        writer = csv.writer(stream)
        fields = ["t", "x", "y", "z", "F", "F2", "peak", "obj_x", "obj_y", "obj_z"]
        writer.writerow(["id", "step", *fields])
        for key in CASES:
            sign = 1 if int(key[-1]) % 2 else -1
            for fault, (force, pose) in itertools.product(FAULTS, SENSOR_MODES):
                name = f"{key}-{fault}-{int(force)}{int(pose)}"
                env = CarryEnv(key, fault, force, pose, sign)

                def sample(row, env=env, name=name):
                    writer.writerow(
                        [
                            name,
                            len(env._log) + 1,
                            *[round(float(row[k]), 7) for k in fields],
                        ]
                    )

                env._arm.emit = sample
                start = env.opening()
                actions = reference(start, env.step)
                result = env.grade()
                episode = dict(
                    id=name,
                    key=key,
                    fault=fault,
                    force=force,
                    pose=pose,
                    sign=sign,
                    initial=env._start_hash,
                    opening=digest(start),
                    **actions,
                    **result,
                )
                eps.append(episode)
                archive[name] = {"start": start, "steps": env._log, "metrics": episode}
                for s in env._log:
                    final = s["reply"]["status"] == "sealed"
                    steps.append(
                        {
                            "id": name,
                            "step": s["i"],
                            "request": compact(s["request"]),
                            "reply": compact(s["reply"]),
                            "servo_path": compact(s["servo_path"]),
                            "peak_N": s["peak_N"],
                            "error_mm": s["error_mm"],
                            "sim_s": s["sim_s"],
                            "reason": result["reason"]
                            if final
                            else s["reply"].get("reason", ""),
                        }
                    )
            print(key, "done", flush=True)
    for key in CASES:
        same = [e for e in eps if e["key"] == key]
        assert len({e["initial"] for e in same}) == 1
        for f, p in SENSOR_MODES:
            assert (
                len({e["opening"] for e in same if e["force"] == f and e["pose"] == p})
                == 1
            )
    rows = []
    for fault, (force, pose) in itertools.product(FAULTS, SENSOR_MODES):
        group = [
            e
            for e in eps
            if (e["fault"], e["force"], e["pose"]) == (fault, force, pose)
        ]
        rows.append(
            {
                "fault": fault,
                "force": force,
                "pose": pose,
                "n": len(group),
                "success": sum(e["success"] for e in group),
                "success_rate": mean(int(e["success"]) for e in group),
                "stops": sum(e["stopped"] for e in group),
                "mean_steps": mean(e["steps"] for e in group),
                "mean_motions": mean(e["motions"] for e in group),
                "attempts_with_grip_fault": sum(
                    e["grip_at"] is not None for e in group
                ),
                "attempts_with_shift_fault": sum(
                    e["shift_at"] is not None for e in group
                ),
            }
        )
        for trigger, delay, channel in (
            ("low_force_at", "force_recovery_steps", "grip"),
            ("misalignment_at", "pose_recovery_steps", "shift"),
        ):
            delays = [e[delay] for e in group if e[trigger] is not None]
            solved = [v for v in delays if v is not None]
            rows[-1][channel + "_events"] = len(delays)
            rows[-1][channel + "_recoveries"] = len(solved)
            rows[-1][channel + "_mean_delay"] = mean(solved) if solved else None
    pairs = []
    for fault, pose in itertools.product(FAULTS, (False, True)):
        b = [e for e in eps if e["fault"] == fault and e["pose"] == pose]
        d = []
        for k in CASES:
            a = {e["force"]: e["success"] for e in b if e["key"] == k}
            d.append(int(a[True]) - int(a[False]))
        pairs.append(
            {
                "fault": fault,
                "pose": pose,
                "n": len(d),
                "wins": d.count(1),
                "ties": d.count(0),
                "losses": d.count(-1),
                "force_gain_pp": 100 * mean(d),
            }
        )
    report = {
        "scope": "D7-L3 MuJoCo 脚本可解性验证，非模型实测",
        "mujoco": mujoco.__version__,
        "cases": len(CASES),
        "episodes": len(eps),
        "step_count": len(steps),
        "labels": LABELS,
        "rows": rows,
        "force_pairs": pairs,
    }
    table(out / "steps.csv", steps)
    table(out / "episodes.csv", eps)
    table(out / "paired.csv", pairs)
    (out / "episodes.json").write_text(
        json.dumps(archive, ensure_ascii=False, indent=1, allow_nan=False)
    )
    (out / "summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    )
    return report


def directions(out=DEST):
    """Separate balanced direction diagnostic. The published 64 trials stay intact."""
    data = json.loads((out / "episodes.json").read_text())
    rows = []
    for key, sign, fault, (force, pose) in itertools.product(
        CASES, (-1, 1), ("shift", "both"), SENSOR_MODES
    ):
        env = CarryEnv(key, fault, force, pose, sign)
        start = env.opening()
        action = reference(start, env.step)
        metrics = env.grade()
        old = data[f"{key}-{fault}-{int(force)}{int(pose)}"]
        other = old["metrics"]
        assert env._start_hash == other["initial"] and start == old["start"]
        repeated = sign == other["sign"]
        if repeated:
            assert env._log == old["steps"]
            assert all(metrics[k] == other[k] for k in metrics)
        rows.append(
            dict(
                key=key,
                fault=fault,
                force=force,
                pose=pose,
                requested_bias_mm=9 * sign,
                repeated_arm=other["id"] if repeated else "",
                initial=env._start_hash,
                opening=digest(start),
                **action,
                **metrics,
            )
        )
    table(out / "direction.csv", rows)
    return len(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["--directions"]:
        print(directions(), "balanced direction diagnostics")
    elif len(sys.argv) == 1:
        print(run()["scope"])
    else:
        raise SystemExit("usage: python -m materials_v3.carry [--directions]")
