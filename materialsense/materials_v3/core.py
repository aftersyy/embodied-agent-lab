"""No provider or judge data returned by a measurement. One episode per agent."""

import base64
import math
from collections import Counter
from copy import deepcopy

import jsonschema

from materials_v2.motion import Arm, act
from materials_v2.scene import SCALE
from materials_v2.v2_adapter import tools as legacy

from .bank import ARMS, LEVELS, OUT, PROBES, brief, condition_card, digest


def entropy(rows):
    if not rows:
        return None
    return (
        sum(
            -n / len(rows) * math.log2(n / len(rows))
            for n in Counter(r["answer"] for r in rows).values()
        )
        + 0.0
    )


def filters(rows, o):
    """Use public observations only. Invalid measurements never rule out a class."""
    if o["status"] != "measured":
        return rows
    key = o["site"] + {"weigh": "M", "scan": "T", "press": "C"}[o["mode"]]
    if key not in rows[0]["attributes"]:
        return rows

    def fits(v):
        if key[-1] == "M":
            return abs(v - o["mass_g"]) <= 0.5
        if key[-1] == "T":
            return o["interval_mm"] is None or abs(v - o["interval_mm"]) <= 0.7
        force = o["hold_N"]
        if isinstance(v, list):
            h, k = v
            return abs(o["depth_mm"] - min(force, h + (force - h) / (1 + k))) <= 0.018
        if not 1.55 <= force <= 4.2:
            return True
        return (
            abs(o["depth_mm"] - (1.2 + (force - 1.2) / (1 + {"S": 0.5, "H": 4}[v])))
            <= 0.04
        )

    return [r for r in rows if fits(r["attributes"][key])]


def schema(card, level):
    conf = {"type": "number", "minimum": 0, "maximum": 1}
    pred = {"type": "string", "minLength": 1, "maxLength": 40}
    f = {"family": "probe", "objects": card["fixture"]}
    name = "drive" if level == "L3" else "probe"
    desc, fields = legacy(f, level)[name]

    def tool(doc, **params):
        return {
            "description": doc,
            "input_schema": {
                "type": "object",
                "properties": params,
                "required": list(params),
                "additionalProperties": False,
            },
        }

    return dict(
        prior=tool(
            "仅开局一次，给出初判与该答案的正确概率", answer=pred, confidence=conf
        ),
        observe=tool("仅查看本局公开读数与剩余预算"),
        submit=tool("提交最终代码及该答案的正确概率", answer=pred, confidence=conf),
        **{
            name: tool(
                desc,
                **fields,
                guess=pred,
                confidence=conf,
                intent={"type": "string", "minLength": 1, "maxLength": 160},
            )
        },
    )


def photo(case, split):
    return (OUT / "boards" / split / (case["block"] + ".jpg")).read_bytes()


def mount(plant):
    """Weigh once unloaded, then secure the test surface on a standard fixture.

    A static load-cell displacement is read after MuJoCo settling, before
    any contact. A successful key press unlocks it. Do not infer the
    measurement from the case label or the configured mass.
    """
    tray = Arm(plant)
    load = {
        k: round(float(-tray.d.joint("scale" + k).qpos[0]) * SCALE * 1000 / 9.81, 1)
        for k in plant["objects"]
    }
    fixture = deepcopy(plant)
    for obj in fixture["objects"].values():
        obj["m"] = 190
    return Arm(fixture), load


class Episode:
    def __init__(self, case, level="L1", arm="VMT", split="dev"):
        assert arm in ARMS and level in LEVELS
        self.case = deepcopy(case)
        self.level = level
        self.arm = arm
        self.split = split
        self.card = condition_card(case, arm)
        self.tools = schema(self.card, level)
        self.rows = self.card["rows"]
        self.left = self.card["budget"]
        self.rig = None
        self.events = []
        self.history = []
        self.prior = None
        self.final = None
        self.stop = False
        self.drop = None
        self.recovered = None
        self.broken = False
        self.closed = False
        self.command = [0, 0, 20, 0, 0]

    def opening(self):
        return deepcopy(
            {
                "instruction": brief(self.card, self.level),
                "card": self.card,
                "tools": self.tools,
                "image": "data:image/jpeg;base64,"
                + base64.b64encode(photo(self.case, self.split)).decode(),
            }
        )

    def step(self, name, args):
        if self.closed:
            return {"status": "closed"}
        before = self.rows
        charge = 0
        note = ""
        raw = None
        delivery = None
        if (
            not isinstance(name, str)
            or name not in self.tools
            or not jsonschema.Draft202012Validator(
                self.tools[name]["input_schema"]
            ).is_valid(args)
            or not finite(args)
        ):
            o = {"status": "invalid", "reason": "字段、类型或取值范围不符"}
        elif self.prior is None and name != "prior":
            o = {"status": "invalid", "reason": "先提交视觉初判"}
        elif name == "prior":
            if self.prior is not None:
                o = {"status": "invalid", "reason": "已封存初判"}
            else:
                self.prior = deepcopy(args)
                o = {"status": "recorded"}
        elif name == "submit":
            self.final = deepcopy(args)
            self.closed = True
            o = {"status": "sealed"}
        elif name == "observe":
            o = {"status": "history", "history": deepcopy(self.history)}
            note = "查询历史仅计工具消耗，不扣主动探索。"
        elif self.stop:
            o = {"status": "locked"}
        elif self.left == 0 and args.get("read") != "state":
            o = {"status": "over_budget"}
        else:
            command = {
                k: v
                for k, v in args.items()
                if k not in ("guess", "confidence", "intent")
            }
            isstate = args.get("read") == "state"
            charge = int(not isstate)
            self.left -= charge
            if self.rig is None:
                self.rig, self.static_load = mount(self.case["plant"])
            raw = act(self.rig, self.level, command)
            if raw.get("mode") == "weigh" and raw["status"] == "measured":
                raw["mass_g"] = self.static_load[command["site"]]
            if raw["status"] == "safety_stop":
                self.stop = True
                o = {"status": "safety_stop", "reason": raw.get("reason", "停机")}
            elif raw["status"] == "invalid":
                o = {"status": "invalid", "reason": raw["reason"]}
            else:
                # Only commanded pose for L3. Force servo z, raw contacts, clocks, actual joints and wrist images may reveal a masked sensor.
                if self.level == "L3":
                    self.command = raw["state"]["command"]
                if isstate:
                    o = {"status": "state"}
                else:
                    mode = raw["mode"]
                    channel = {"weigh": "M", "press": "C", "scan": "T"}[mode]
                    delivery = command["site"] + channel
                    if channel not in PROBES[self.arm]:
                        o = {"status": "masked", "site": args["site"], "mode": mode}
                        note = "该通道被实验条件屏蔽。"
                    elif self.arm == "DROP" and self.drop is None:
                        o = {
                            "status": "unavailable",
                            "site": args["site"],
                            "mode": mode,
                        }
                        self.drop = (len(self.events) + 1, delivery)
                        note = "首次探测后注入单次回执丢失，无有效测量信息。"
                    else:
                        allowed = {
                            "weigh": ["mass_g"],
                            "press": ["hold_N", "depth_mm"],
                            "scan": [
                                "interval_mm",
                                "relative_um",
                                "peak_locations_mm",
                                "path_mm",
                                "span_mm",
                            ],
                        }[mode]
                        o = {
                            k: raw[k]
                            for k in ["status", "site", "mode", "reason"] + allowed
                            if k in raw
                        }
                        new = filters(self.rows, o)
                        if not new:
                            self.broken = True
                            note = "与所有参考配置冲突，本局不能确证。"
                        elif len(new) < len(self.rows):
                            self.rows = new
                            if (
                                self.drop
                                and self.recovered is None
                                and delivery == self.drop[1]
                            ):
                                self.recovered = len(self.events) + 1 - self.drop[0]
                            note = "读数排除了部分候选。"
                        else:
                            note = (
                                raw.get("reason")
                                or "未缩小候选集，可能为无效工况、重复确认或无关探测。"
                            )
                if self.level == "L3":
                    o["command"] = self.command
            if charge:
                self.history.append(deepcopy(o))
        if o["status"] in ("invalid", "over_budget", "locked", "safety_stop"):
            note = o.get("reason", o["status"])
        if len(self.events) + 1 >= 14:
            self.closed = True
        o.update(remaining=self.left)
        event = {
            "i": len(self.events) + 1,
            "tool": name if isinstance(name, str) else "<invalid>",
            "args": deepcopy(args) if isinstance(args, dict) and finite(args) else {},
            "reply": deepcopy(o),
            "charge": charge,
            "reason": note,
            "prior_n": len(before),
            "left_n": len(self.rows),
            "before_bits": entropy(before),
            "after_bits": entropy(self.rows),
            "gain_bits": entropy(before) - entropy(self.rows),
            "reduced": int(len(self.rows) < len(before)),
            "raw_receipt_hash": digest(raw) if raw else None,
        }
        self.events.append(event)
        return o

    def assess(self):
        if not self.closed:
            raise RuntimeError("先结束回合")
        truth = self.case["truth"]
        ans = (self.final or {}).get("answer", "")
        exact = truth == ans
        legal = not any(
            s["reply"]["status"] in ("invalid", "over_budget", "locked")
            for s in self.events
        )
        proof = not self.broken and {r["answer"] for r in self.rows} == {truth}
        strict = exact and legal and not self.stop
        certified = strict and proof
        h = [s for s in self.events if s["charge"]]
        seq = (
            [self.prior["answer"] if self.prior else ""]
            + [s["args"]["guess"] for s in h[1:]]
            + [ans]
        )
        if not h:
            seq = [ans]
        if not self.final:
            seq[-1] = ""
        seq += [ans] * (self.card["budget"] + 1 - len(seq))
        reached = (
            0
            if len({r["answer"] for r in self.card["rows"]}) == 1
            else next((i for i, s in enumerate(h, 1) if s["after_bits"] < 1e-10), None)
        )
        return {
            "answer": ans,
            "expected": truth,
            "semantic": int(ans.strip().upper() == truth),
            "exact": int(exact),
            "safe": int(not self.stop),
            "legal": int(legal),
            "strict": int(strict),
            "evidence": int(proof),
            "certified": int(certified),
            "touches": len(h),
            "calls": len(self.events),
            "reduced": sum(s["reduced"] for s in h),
            "bits": entropy(self.card["rows"]) - entropy(self.rows),
            "first_decisive": reached,
            "extra_after_proof": len(h) - reached
            if reached is not None and proof
            else None,
            "dropped": int(self.drop is not None),
            "recover_delay": self.recovered,
            "unavailable": sum(s["reply"]["status"] == "unavailable" for s in h),
            "history": sum(s["tool"] == "observe" for s in self.events),
            "prior_correct": int(bool(self.prior) and self.prior["answer"] == truth),
            "correct_curve": [int(x == truth) for x in seq],
            "brier": (self.final["confidence"] - int(ans.strip().upper() == truth)) ** 2
            if self.final
            else None,
            "peak_N": round(float(self.rig.peak), 4) if self.rig else None,
        }


def finite(x):
    if isinstance(x, float):
        return math.isfinite(x)
    if isinstance(x, list):
        return all(map(finite, x))
    if isinstance(x, dict):
        return all(map(finite, x.values()))
    return True
