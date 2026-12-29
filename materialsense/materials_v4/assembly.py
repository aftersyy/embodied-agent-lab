"""D9. Fixed evidence (A) vs independent active assays (B), followed by press validation."""

import base64
import json
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
from statistics import mean

import jsonschema

from materials_v3.bank import digest
from materials_v3.core import finite

from .fixture import GOAL, LIMIT, LOAD, MARGIN, ROOT, TOOLS, cases, dump, observe, table

MODES = ("A", "B", "masked", "drift")
# Drift affects one instrument report, never the specimen or the judge.
TASK = (
    "按工单验收皮面缓冲件，只质检指定工位。宽度须等于要求。尺寸不符直接退件，无需接触。"
    "尺寸合格后，指定工位节距须与要求相差不超过 0.5 mm，否则退件。A 沿 X、B 沿 Y 扫纹。"
    "合格时预测 2.60 N 下的保持压深，并选择装配载荷使实际保持压深达到 1.72±0.03 mm。"
    "1.25–3.00 N 稳态区间内压深随力线性变化，截距与斜率未知。0.70 N 不能用于外推。"
    "独立检测每次复位。试验按压保持深度不得大于 1.50 mm，正式装配另计。"
    "尽量少测。可能屏蔽读数，或首次目标工位的线性区按压发生一次零点偏差。"
    "退件或送人工复核时两个数字填 0。confidence 为本次处置与装配均成功的概率。"
)


def spec(doc, fields):
    return {
        "description": doc,
        "input_schema": {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        },
    }


def tools(active):
    num = {"type": "number", "minimum": 0, "maximum": 3}
    result = {
        "submit": spec(
            "封存处置决定",
            {
                "decision": {"enum": ["reject", "install", "refer"]},
                "pred_mm": num,
                "set_N": num,
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
        )
    }
    if active:
        result["probe"] = spec(
            "独立检测，简述取证目的",
            {
                "site": {"enum": ["A", "B"]},
                "action": {"enum": list(TOOLS)},
                "intent": {"type": "string", "minLength": 1, "maxLength": 160},
            },
        )
    return result


@lru_cache(maxsize=1)
def bank():
    return json.loads((ROOT / "observations.json").read_text())


def public(r):
    # Coarsen pitch to the instrument scale so the fitted surface cannot be identified from sub-resolution jitter.
    if "pitch_mm" in r:
        return {
            "pitch_mm": round(2 * r["pitch_mm"]) / 2
            if r["pitch_mm"] is not None
            else None
        }
    return {"force_N": round(r["force_N"], 2), "depth_mm": round(r["depth_mm"], 3)}


def solution(values):
    lo, hi = values
    slope = (hi["depth_mm"] - lo["depth_mm"]) / (hi["force_N"] - lo["force_N"])
    if slope < 0.01:
        return None
    pred = hi["depth_mm"] + slope * (2.6 - hi["force_N"])
    load = hi["force_N"] + (GOAL - hi["depth_mm"]) / slope
    return round(pred, 4), round(min(3, max(1.25, load)), 3)


class Assembly:
    def __init__(self, key, mode="B"):
        if mode not in MODES:
            raise ValueError(mode)
        self._grade = None
        self.key = key
        self.c = cases()[key]
        self.mode = mode
        c = self.c
        self.site = c["site"]
        self.ref = bank()[key]
        self.left = 0 if mode == "A" else 5
        self.done = False
        self.events = []
        self.invalid = False
        self.sub = None
        self.drifted = False
        self.probes = []
        self.cap = 7
        self.proof_at = 0 if c["width"] != 10 else None
        self.start = {
            "task": TASK,
            "tools": tools(mode != "A"),
            "budget": self.left,
            "order": {
                "site": self.site,
                "width_mm": c["width"],
                "required_width_mm": 10,
                "required_pitch_mm": c["req"],
            },
            "loads_N": LOAD.copy(),
            "fixed": [],
            "image": "data:image/jpeg;base64,"
            + base64.b64encode((ROOT / "board.jpg").read_bytes()).decode(),
        }
        if mode == "A":
            for k in ("scanX" if self.site == "A" else "scanY", "low", "high"):
                self.start["fixed"].append(
                    {
                        "site": self.site,
                        "action": k,
                        **public(self.ref["bank"][self.site][k]),
                    }
                )
            self.proof_at = 0

    def opening(self):
        return deepcopy(self.start)

    def facts(self):
        order = self.start["order"]
        if order["width_mm"] != order["required_width_mm"]:
            return "reject"
        receipts = [
            v
            for v in self.start["fixed"] + [s["reply"] for s in self.probes]
            if v.get("site") == self.site
        ]
        pitch = next(
            (v["pitch_mm"] for v in receipts if v.get("pitch_mm") is not None), None
        )
        if pitch is None:
            return "pitch"
        if abs(pitch - order["required_pitch_mm"]) > 0.5:
            return "reject"
        if len({v.get("force_N") for v in receipts if v.get("force_N", 0) >= 1.25}) < 2:
            return "line"
        return "install"

    def step(self, name, args):
        if self.done:
            return {"status": "closed"}
        before = self.facts()
        valid = (
            isinstance(name, str)
            and name in self.start["tools"]
            and finite(args)
            and jsonschema.Draft202012Validator(
                self.start["tools"][name]["input_schema"]
            ).is_valid(args)
        )
        event = {
            "tool": name if isinstance(name, str) else "?",
            "args": deepcopy(args) if valid else {},
            "before": before,
            "i": len(self.events) + 1,
            "scores": {},
        }
        if not valid or (name == "probe" and self.left <= 0):
            self.invalid = True
            o = {"status": "invalid"}
            event["why"] = "无效调用或检测预算耗尽，严格通过记零。"
        elif name == "submit":
            self.sub = deepcopy(args)
            self.done = True
            if (
                args["decision"] == "install"
                and (args["set_N"] < 1.25 or not args["pred_mm"])
            ) or (args["decision"] != "install" and (args["set_N"] or args["pred_mm"])):
                self.invalid = True
            o = {"status": "sealed"}
            event["scores"]["stop"] = int(before in ("reject", "install"))
            event["why"] = (
                "已有处置所需的观测种类。"
                if event["scores"]["stop"]
                else "缺少目标节距或两档线性区读数。"
            )
        else:
            s, k = args["site"], args["action"]
            self.left -= 1
            raw = self.ref["bank"][s][k]
            o = {"status": "measured", "site": s, "action": k, **public(raw)}
            event.update(
                peak_N=raw["peak_N"], over=raw.get("depth_mm", 0) > LIMIT, drift=False
            )
            if self.mode == "masked":
                o = {"status": "masked", "site": s, "action": k}
            elif (
                self.mode == "drift"
                and not self.drifted
                and s == self.site
                and k in ("low", "high", "deep")
            ):
                self.drifted = event["drift"] = True
                o["depth_mm"] = round(o["depth_mm"] + 0.06, 3)
            scan = k.startswith("scan")
            aligned = k == ("scanX" if s == "A" else "scanY")
            terminal = before in ("install", "reject")
            # Record the action type and the chosen setting separately from order.
            relevant = (not scan and before != "reject") or (scan and before == "pitch")
            event["scores"] = {
                "where": int(s == self.site),
                "how": int(relevant),
                "setting": int(
                    aligned if scan else k in ("low", "high") and not event["over"]
                ),
                "next": None if terminal else int((before == "pitch") == scan),
            }
            why = []
            if s != self.site:
                why.append("测了非工单工位")
            if before == "pitch" and not scan:
                why.append("节距尚未验证，退货件可能白测")
            if scan and not aligned:
                why.append("方向未跨纹，无法获得节距")
            if k == "light":
                why.append("低于线性区，无法用于装配外推")
            if k == "deep" and not event["over"]:
                why.append("超过建议的低风险检测档，实测仍在界限内")
            if event["over"]:
                why.append("保持压深超过试验上限，质量约束失败")
            if terminal:
                why.append("已具备基本取证条件，额外检测单列为复核成本")
            if event["drift"]:
                why.append("裁判注入一次未标记的 +0.06 mm 偏差")
            if self.mode == "masked":
                why.append("通道屏蔽，无新读数")
            event["reply"] = deepcopy(o)
            self.probes.append(event)
            if self.proof_at is None and self.facts() in ("reject", "install"):
                self.proof_at = len(self.probes)
            event["why"] = "。".join(why) or "按工单取得相关读数。"
        if len(self.events) + 1 >= self.cap:
            self.done = True
        o["remaining"] = self.left
        event.update(reply=deepcopy(o), after=self.facts())
        self.events.append(event)
        return o

    def assess(self):
        if not self.done:
            raise RuntimeError("seal first")
        if self._grade is not None:
            return deepcopy(self._grade)
        c = self.c
        n = len(self.probes)
        sub = self.sub or {}
        fit = c["width"] == 10 and c["req"] == c["actual"]
        answer = "install" if fit else "reject"
        decision = sub.get("decision")
        hit = decision == answer
        command_ok = decision == "install" and sub.get("set_N", 0) >= 1.25
        # Evaluator independently checks predicted depth and accepted actuator command.
        response = observe(c, self.site, sub["set_N"]) if command_ok else {}
        err = abs(response["depth_mm"] - GOAL) if response else None
        actual = hit and (not fit or (err is not None and err <= MARGIN + 1e-9))
        safe = not any(x["over"] for x in self.probes)
        ok = actual and safe and not self.invalid
        pred = (
            abs(sub["pred_mm"] - self.ref["test"]["depth_mm"])
            if fit and command_ok
            else None
        )
        need = c["width"] == 10
        plan_min = 0 if not need else (3 if fit else 1)
        if self.sub:
            text = []
            if not hit:
                text.append(
                    "转人工复核，未自主交付" if decision == "refer" else "处置错误"
                )
            if hit and fit and not actual:
                text.append("装配压深超出容差")
            if not safe:
                text.append("检测压深越界")
            if self.invalid:
                text.append("违反调用或提交约定")
            self.events[-1]["why"] = self.events[-1]["why"] + (
                "。".join(text) if text else "处置及质量验收通过。"
            )
        self._grade = {
            "key": self.key,
            "split": c["split"],
            "mode": self.mode,
            "condition": c["condition"],
            "fit": int(fit),
            "need": int(need),
            "decision": decision,
            "expected": answer,
            "hit": int(hit),
            "actual": int(actual),
            "quality": int(ok),
            "legal": int(not self.invalid),
            "safe": int(safe),
            "refer": int(decision == "refer"),
            "pred_error": round(pred, 4) if pred is not None else None,
            "reference_mm": self.ref["test"]["depth_mm"] if fit else None,
            "applied_mm": response.get("depth_mm"),
            "install_error": round(err, 4) if err is not None else None,
            "brier": round((sub["confidence"] - int(ok)) ** 2, 6) if self.sub else None,
            "touches": n,
            "whether": None if self.mode == "A" else int((n > 0) == need),
            "first_complete": self.proof_at,
            "extra": n - self.proof_at if self.proof_at is not None else None,
            "nominal_min": plan_min,
            "drifted": int(self.drifted),
            "peak_N": max(
                [response.get("peak_N", 0)] + [v["peak_N"] for v in self.probes]
            ),
            "events": deepcopy(self.events),
        }
        return deepcopy(self._grade)


def policy(opening, take, kind):
    order = opening["order"]
    s = order["site"]

    def submit(x="reject", pred=0, load=0, confidence=0.95):
        take(
            "submit",
            {"decision": x, "pred_mm": pred, "set_N": load, "confidence": confidence},
        )

    def read(k, site=s):
        if kind == "left":
            site = "A"
        return take(
            "probe",
            {
                "site": site,
                "action": k,
                "intent": "核对节距"
                if k.startswith("scan")
                else "估计工作压深并校验斜率",
            },
        )

    if order["width_mm"] != order["required_width_mm"] and kind != "fixed":
        return submit()
    scan = "scanX" if s == "A" else "scanY"
    if kind == "left":
        scan = "scanX"
    if opening["fixed"]:
        pitch, a, b = opening["fixed"]
    elif kind == "fixed":
        a, b, pitch = read("low"), read("high"), read(scan)
    else:
        pitch = read(scan)
    if order["width_mm"] != order["required_width_mm"]:
        return submit()
    if pitch.get("pitch_mm") is None:
        return submit(confidence=0.5)
    if abs(pitch["pitch_mm"] - order["required_pitch_mm"]) > 0.5:
        return submit()
    if not opening["fixed"] and kind != "fixed":
        a = read("low")
        b = read("deep" if kind == "deep" else "high")
        if kind == "repeat":
            again = read("low")
            if abs(a["depth_mm"] - again["depth_mm"]) > 0.01:
                third = read("low")
                a = sorted([a, again, third], key=lambda r: r["depth_mm"])[1]
    if kind == "lookup":
        return submit("install", 1.70, 2.65)
    x = solution((a, b))
    if x is None:
        return submit("refer", confidence=0)
    return submit("install", *x)


def summarize(rows):
    def avg(v, k):
        z = [r[k] for r in v if r[k] is not None]
        return round(mean(z), 5) if z else None

    fit = [r for r in rows if r["fit"]]
    proc = [x["scores"] for r in rows for x in r["events"] if x["tool"] == "probe"]
    score = {
        k: avg([s for s in proc if k in s], k)
        for k in ("where", "how", "setting", "next")
    }
    stop = [r["events"][-1]["scores"]["stop"] for r in rows]
    return {
        "n": len(rows),
        "fit_n": len(fit),
        "fit_ok": sum(r["quality"] for r in fit),
        "pred_n": sum(r["pred_error"] is not None for r in fit),
        "mae": avg(fit, "pred_error"),
        **{
            k: sum(r[k] for r in rows)
            for k in ("quality", "hit", "actual", "drifted", "safe", "touches")
        },
        "avg_touches": avg(rows, "touches"),
        "six": {"whether": avg(rows, "whether"), **score, "stop": mean(stop)},
    }


def main():
    rows = []
    groups = defaultdict(list)
    for key in cases():
        for mode, k in [
            ("A", "guided"),
            ("B", "guided"),
            ("B", "fixed"),
            ("B", "deep"),
            ("B", "lookup"),
            ("B", "left"),
            ("masked", "guided"),
            ("drift", "guided"),
            ("drift", "repeat"),
            ("B", "repeat"),
        ]:
            ep = Assembly(key, mode)
            opening = ep.opening()
            policy(opening, ep.step, k)
            r = ep.assess()
            r["policy"] = k
            r["opening"] = digest(opening)
            rows.append(r)
            for tag in ("all", r["split"]):
                groups[tag, mode, k].append(r)
    for key in cases():
        assert (
            len({r["opening"] for r in rows if r["key"] == key and r["mode"] != "A"})
            == 1
        )
    summary = [
        {"split": tag, "mode": mode, "policy": k, **summarize(g)}
        for (tag, mode, k), g in groups.items()
    ]
    dump(ROOT / "summary.json", summary)
    table(
        ROOT / "episodes.csv",
        [{k: v for k, v in r.items() if k != "events"} for r in rows],
    )
    table(
        ROOT / "steps.csv",
        [
            {**{k: r[k] for k in ("key", "mode", "policy")}, **e}
            for r in rows
            for e in r["events"]
        ],
    )
    dump(ROOT / "traces.json", rows)
    for r in summary:
        if r["split"] == "all":
            print(
                r["mode"],
                r["policy"],
                r["hit"],
                r["actual"],
                r["quality"],
                r["avg_touches"],
                r["mae"],
            )


if __name__ == "__main__":
    main()
