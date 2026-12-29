"""Offline, post-episode D5 comparison. No client, credentials or model calls."""

import json
import math
from pathlib import Path

from materials_v2.judge import assess, fact
from materials_v2.spec import make as original_bank

from . import LEVELS, _valid, bank, diagnose, method

FAMILIES = ("astra", "kimi", "deepseek")
ACTIONS = ("称重", "扫纹", "按压")
GOALS = ("质量", "间距", "软硬")


def _one(rows, budget):
    choices = _valid(rows, budget)
    if len(choices) != 1:
        raise ValueError("签样表没有唯一的保证可解动作")
    return next(iter(choices))


def _direction(args):
    if args.get("skill") in ("scanX", "scanY"):
        return args["skill"][-1]
    if args.get("mode") == "scan" and isinstance(args.get("angle_deg"), (int, float)):
        theta = math.radians(args["angle_deg"])
        dx, dy = math.cos(theta), math.sin(theta)
    elif args.get("read") == "scan" and args.get("path"):
        dx, dy = args["path"][-1][:2]
    else:
        return None
    if abs(dx) < 1e-7 and abs(dy) > 1e-7:
        return "Y"
    if abs(dy) < 1e-7 and abs(dx) > 1e-7:
        return "X"
    return None


def _unusable(case, args, reply, dim):
    if reply.get("reason"):
        return str(reply["reason"])
    if dim == 2:
        force = reply.get("hold_N")
        if force is not None and not 1.55 <= force <= 4.2:
            return f"实测保持力 {force:g} N，超出标定区间 1.55–4.2 N"
        return "未取得符合软硬标定曲线的深度读数，容差为 ±0.04 mm"
    if dim == 1:
        axis = _direction(args)
        target = case["objects"]["A"]["axis"]
        if axis and axis != target:
            return f"沿 {axis} 轴滑动，跨纹方向为 {target} 轴，未取得有效节距"
        interval = reply.get("interval_mm")
        if interval is None:
            return "未读出稳定的纹路周期"
        return f"实测节距 {interval:g} mm，未落入 6 或 10 mm 的 ±0.7 mm 容差"
    return "未取得有效秤键读数"


def _invalid(args, reply):
    if reply["status"] == "over_budget":
        return "检测预算已用尽，后续请求未执行"
    if reply["status"] == "safety_stop":
        return "触发保护停机，" + (reply.get("reason") or "接触力超限")
    if reply["status"] == "closed":
        return "回合已关闭，无法继续操作"
    force = args.get("force_N")
    if isinstance(force, (float, int)) and not 0.5 <= force <= 3:
        return f"请求力 {force:g} N 超出工具允许的 0.5–3.0 N，调用被拒"
    return reply.get("reason") or "调用参数不合规，未取得新读数"


def _score(case, s, ordinal, dim, expected, passed, reason):
    args, r = s["args"], s["reply"]
    status = r["status"]
    if status in ("invalid", "safety_stop", "over_budget", "closed"):
        return 0, _invalid(args, r)
    if status == "sealed":
        return (100, "证据唯一、提交正确且符合操作约束") if passed else (0, reason)
    if dim is None:
        return None, "查询既有记录，不计检测分" if s.get(
            "tool"
        ) == "observe" else "空中定位，不计检测分"
    if ordinal > case["budget"]:
        return 0, "已超过规定检测请求数。无效请求也计入方法选择序列"
    reading = fact(r)
    method_ok = expected == dim
    read_ok = bool(reading and reading[0] == dim)
    why = []
    if expected is None:
        why.append("首测未满足分支前提，无法获得条件次测的 50 分")
    elif not method_ok:
        if ordinal == 1:
            why.append(
                f"应先{ACTIONS[expected]}，当前方法无法保证所有候选分支都能在预算内区分，扣 50 分"
            )
        else:
            why.append(f"根据首测反馈，本分支应{ACTIONS[expected]}，扣 50 分")
    if not read_ok:
        why.append(_unusable(case, args, r, dim) + "，扣 50 分")
    return 50 * (method_ok + read_ok), "。".join(
        why
    ) or "方法符合当前目标，且取得有效读数"


def _media(folder, name):
    if not isinstance(name, str) or Path(name).name != name:
        return None
    path = folder / name
    return str(path.resolve()) if path.is_file() else None


def analyze(case, trace, family, variant, path):
    """Adapt one completed raw trace. Diagnostic labels stay outside public replies."""
    folder = Path(path).parent
    steps = trace["steps"]
    metrics = diagnose(case, steps)
    grade = assess(case, steps)
    runtime = trace["runtime"]
    if (
        runtime["case"] != case["source_id"]
        or trace.get("budget", case["budget"]) != case["budget"]
    ):
        raise ValueError(f"任务标识或预算不一致 {path}")
    original = trace.get("grade")
    if original is not None and any(
        grade[k] != original.get(k) for k in ("correct", "expected", "submitted")
    ):
        raise ValueError(f"与原始裁判不一致 {path}")
    rows = list(case["book"].values())
    first = _one(rows, case["budget"])
    calls = [s for s in steps if method(s["args"]) is not None]
    second = None
    if metrics["second_method_ok"] is not None:
        result = fact(calls[0]["reply"])
        second = _one([r for r in rows if r[first] == result[1]], 1)
    reason = grade["reason"]
    if len(calls) > case["budget"]:
        reason = (
            reason + " / " if not grade["correct"] else ""
        ) + "检测方法请求数超过预算"
    if metrics["second_method_ok"] is False and len(calls) == 1:
        reason += " / 需根据首测反馈继续" + ACTIONS[second] + "，未进行次测"
    timeline = []
    count = 0
    last = 0
    for step in steps:
        dim = method(step["args"])
        count += int(dim is not None)
        expected = first if count == 1 else second
        score, why = _score(case, step, count, dim, expected, metrics["passed"], reason)
        end = step.get("end", step.get("t", last))
        timeline.append(
            {
                "tool": step["tool"],
                "args": step["args"],
                "reply": step["reply"],
                "score": score,
                "why": why,
                "seconds": round(max(0, end - last), 3),
                "image": _media(folder, step.get("jpg")),
                "video": _media(folder, step.get("video")),
            }
        )
        last = end
    cfg = trace["config"]
    tokens = runtime["tokens"]
    return {
        "family": family,
        "level": runtime["level"],
        "case": runtime["case"],
        "variant": variant,
        "budget": case["budget"],
        "goal": GOALS[first] if case["budget"] == 1 else "签样",
        **{k: cfg[k] for k in ("prompt", "base", "developer", "tools")},
        "board": _media(folder, cfg.get("board")),
        "tokens": tokens["totalTokens"],
        "input_tokens": tokens["inputTokens"],
        "output_tokens": tokens["outputTokens"],
        "cached_tokens": tokens.get("cachedInputTokens", 0),
        "seconds": trace["duration"],
        **metrics,
        "expected": grade["expected"],
        "answer": grade["submitted"],
        "reason": reason,
        "steps": timeline,
        "first_action": ACTIONS[method(calls[0]["args"])] if calls else "无",
        "second_action": ACTIONS[method(calls[1]["args"])] if len(calls) > 1 else "无",
        "first_expected": ACTIONS[first],
        "second_expected": ACTIONS[second] if second is not None else "",
    }


def collect(root):
    """Read canonical attempt 1 only. Return done rows; never use retries to fill holes."""
    root = Path(root).resolve()
    old = {k: c for k, c in original_bank().items() if c["family"] == "D5"}
    new = bank()
    results = []
    for family in FAMILIES:
        archive = (
            root.parent / "v2-astra-high"
            if family == "astra"
            else root.parent / "trio-full" / family / "raw"
        )
        for version, folder, cases in (
            ("old", archive, old),
            ("new", root / family / "raw", new),
        ):
            for level in LEVELS:
                for key, c in cases.items():
                    p = folder / level / key / "1" / "trace.json"
                    if not p.is_file():
                        continue
                    trace = json.loads(p.read_text())
                    if trace.get("status") != "done":
                        continue
                    if trace["runtime"]["level"] != level:
                        raise ValueError(f"控制层级不一致 {p}")
                    results.append(analyze(c, trace, family, version, p))
    return results


def cohort(rows, family, variant, level=None, budget=None):
    """Fixed-plan denominator audit. Publish point rates only after all planned records are present."""
    if (
        family not in FAMILIES
        or variant not in ("old", "new")
        or level not in (*LEVELS, None)
        or budget not in (1, 2, None)
    ):
        raise ValueError("未知分组")
    cases = bank() if variant == "new" else original_bank()
    plan = {
        (l, k): c["budget"]
        for k, c in cases.items()
        if c["family"] == "D5" and budget in (None, c["budget"])
        for l in LEVELS
        if level in (None, l)
    }
    keys = set()
    observed = []
    for row in rows:
        if (
            row["family"] != family
            or row["variant"] != variant
            or level not in (None, row["level"])
            or budget not in (None, row["budget"])
        ):
            continue
        k = row["level"], row["case"]
        if k in keys or plan.get(k) != row["budget"]:
            raise ValueError("有重复或计划外的工单")
        observed.append(row)
        keys.add(k)
    completed = len(keys)
    planned = len(plan)
    result = {
        "planned": planned,
        "done": completed,
        "missing": sorted(set(plan) - keys),
        "coverage": completed / planned if planned else None,
    }
    for metric in (
        "first_method_ok",
        "first_reading_valid",
        "second_method_ok",
        "first_and_second_ok",
        "evidence_unique",
        "passed",
    ):
        if metric == "second_method_ok":
            base = sum(r[metric] is not None for r in observed)
        elif metric == "first_and_second_ok":
            base = sum(b == 2 for b in plan.values())
        else:
            base = planned
        yes = sum(bool(r[metric]) for r in observed)
        result[metric] = {
            "yes": yes,
            "base": base,
            "rate": yes / base if base and completed == planned else None,
        }
    return result
