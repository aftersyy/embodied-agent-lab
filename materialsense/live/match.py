"""Trusted trial state. The policy only receives the return values of call()."""

import csv
import json
import math
import secrets
import time
from pathlib import Path

from bench import Action, Workbench, report

MODEL = "gpt-6.3-astra"
EFFORT = "max"
LIMIT = 14
SLOTS = "ABCDEF"
COST = {"press": 1, "slide": 3}
TASK = (
    "A 是参考签样，B 至 F 中恰有两块在 1.5 N 下的支承位移与 A 相差不超过 0.10 mm。"
    "其中最多一块同时满足稳态滑动力比与 A 的绝对差不超过 0.04。力比为切向力除以法向力。"
    "找出同时合格的一块，没有则提交 NONE。使用 Shadow Hand 食指，目标法向力 1.5 N。"
    "预算 14 点，含首次滑测 A 的 3 点。按压 1 点测位移，滑动 3 点同时测位移和滑动段两种力与力比。"
    "每次试验结束机械臂抬指复位。观察和提交免费，最多提交一次。"
)
GUIDANCE = (
    "请先调用 observe，再用 slide 测量签样 A。之后自主决定实验顺序，每次仅调用一个工具，收到结果后再判断下一步。"
    "每条动作指令的 intent 是展示给观众的简短中文实验目的，结合已得读数写一句话。"
    "仅描述可验证的依据与要执行的操作，禁止提供隐含思维过程。用 submit 封存结论，intent 列明关键数据。"
    "提交后只用一句话说明你的结论与用点，勿推测系统判分。"
)
HELP = {
    "observe": "查看任务、已测读数和剩余点数。",
    "press": "食指按压试样，消耗 1 点。",
    "slide": "食指按压后滑动，消耗 3 点。",
    "submit": "提交符合条件的试样或 NONE，封存后不能再修改。",
}


def write_json(path, obj):
    path = Path(path)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    temp.replace(path)


def new_board():
    # One positive trial for the live demonstration; the player must verify it.
    rng = secrets.SystemRandom()
    k = rng.choice([750, 1250])
    ref, yes, no = rng.choice([(0.35, 0.36, 0.61), (0.62, 0.61, 0.36)])
    ks = [k - k // 50, k + k // 50]
    rng.shuffle(ks)
    options = [(ks[0], yes), (ks[1], no), (500, 0.36), (1000, 0.61), (1800, 0.48)]
    rng.shuffle(options)
    return dict(zip(SLOTS, [(k, ref), *options], strict=True))


def set_board(bench, layout):
    for slot, (k, mu) in layout.items():
        bench.m.joint("travel_" + slot).stiffness[0] = k
        bench.m.geom("face_" + slot).friction[0] = mu


def observed(action, rows):
    r = report(action, rows)
    keys = (
        "press_N",
        "normal_N",
        "tangent_N",
        "min_reading_N",
        "max_N",
        "compression_mm",
        "slide_mm",
    )
    if (
        not all(math.isfinite(r[k]) for k in keys)
        or r["other_contacts"]
        or abs(r["press_N"] - 1.5) > 0.05
        or r["min_reading_N"] < 1.2
        or r["max_N"] > 1.98
        or (action.mode == "slide" and (r["slide_mm"] < 4 or r["normal_N"] < 1.2))
    ):
        return {"status": "unreliable_contact"}
    out = {
        "status": "measured",
        "hold_N": round(r["press_N"], 2),
        "compression_mm": round(r["compression_mm"], 2),
    }
    if action.mode == "slide":
        fn, ft = round(r["normal_N"], 2), round(r["tangent_N"], 2)
        out.update(normal_N=fn, tangent_N=ft, ratio=round(ft / fn, 4))
    return out


def verify(layout):
    # Independent post-run audit on all six sites, never accessible to Codex.
    bench = Workbench()
    set_board(bench, layout)
    readings = {}
    for slot in SLOTS:
        a = Action(slot, "index", "slide", 1.5)
        readings[slot] = observed(a, list(bench.run(a)))
        if readings[slot]["status"] != "measured":
            raise RuntimeError("Calibration check failed")
    near = [
        s
        for s in SLOTS[1:]
        if abs(readings[s]["compression_mm"] - readings["A"]["compression_mm"])
        <= 0.1 + 1e-9
    ]
    matches = [
        s
        for s in near
        if abs(readings[s]["ratio"] - readings["A"]["ratio"]) <= 0.04 + 1e-9
    ]
    if len(near) != 2 or len(matches) > 1:
        raise RuntimeError("Ambiguous test")
    return {
        "reference_measurements": readings,
        "near": near,
        "correct_answer": matches[0] if matches else "NONE",
    }


def save_sensor_log(folder, step, action, rows):
    with (folder / f"{step:02d}-{action.mode}-{action.sample}.csv").open(
        "w", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=vars(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    name: round(float(v), 7) if name != "stage" else v
                    for name, v in vars(row).items()
                }
            )


class Trial:
    def __init__(self, folder, bridge, layout=None):
        self.path = folder
        self.bridge = bridge
        self.layout = layout or new_board()
        self.bench = Workbench()
        set_board(self.bench, self.layout)
        self.left = LIMIT
        self.ledger = []
        self.calls = 0
        self.submission = None
        self.timeline = []
        self.result = None
        self.sdk_ready = False
        self.message = ""
        self.runtime = {}
        self.started = time.monotonic()

    def begin(self):
        self.started = time.monotonic()
        self.path.mkdir(parents=True, exist_ok=False, mode=0o700)
        (self.path / "sensors").mkdir()
        write_json(self.path / "private.json", {"layout": self.layout})
        (self.path / "prompt.txt").write_text(TASK + "\n" + GUIDANCE + "\n")
        self.record("start", model=MODEL, limit=LIMIT)

    def clock(self):
        return round(time.monotonic() - self.started, 3)

    def record(self, event, **kwargs):
        data = {"s": self.clock(), "type": event, **kwargs}
        self.timeline.append(data)
        with (self.path / "events.jsonl").open("a") as f:
            f.write(json.dumps(data, ensure_ascii=False, allow_nan=False) + "\n")
        if event in {"decision", "reading", "submit", "error", "runtime", "finish"}:
            print(json.dumps(data, ensure_ascii=False), flush=True)
        return data

    def call(self, name, sample=None, intent=""):
        if self.submission is not None:
            return {"status": "closed"}
        self.calls += 1
        if self.calls > 24:
            raise RuntimeError("Too many calls")
        if name == "observe":
            self.record("observe", remaining=self.left)
            return {"task": TASK, "remaining": self.left, "history": list(self.ledger)}
        if not intent.strip() or len(intent) > 100:
            return {"status": "需简述公开动作目的"}
        intent = " ".join(intent.split())
        if name == "submit":
            if sample not in [*SLOTS[1:], "NONE"]:
                return {"status": "invalid"}
            if not self.ledger:
                return {"status": "measure_first"}
            self.submission = self.record(
                "submit", sample=sample, intent=intent, spent=LIMIT - self.left
            )
            self.bridge.ask("sealed", self.submission)
            return {"status": "sealed", "submitted": sample, "spent": LIMIT - self.left}
        if name not in COST or sample not in list(SLOTS):
            return {"status": "invalid"}
        if not self.ledger and (name, sample) != ("slide", "A"):
            return {"status": "please_slide_A_first"}
        if self.left < COST[name]:
            return {"status": "over_budget", "remaining": self.left}
        self.left -= COST[name]
        step = len(self.ledger) + 1
        action = Action(sample, "index", name, 1.5)
        decision = self.record(
            "decision",
            step=step,
            tool=name,
            sample=sample,
            intent=intent,
            remaining=self.left,
        )
        rows = self.bridge.ask("motion", (decision, action))
        data = observed(action, rows)
        save_sensor_log(self.path / "sensors", step, action, rows)
        measurement = {
            "step": step,
            "tool": name,
            "sample": sample,
            **data,
            "remaining": self.left,
        }
        self.ledger.append(measurement)
        self.record("reading", **measurement)
        self.bridge.ask("reading", measurement)
        return measurement
