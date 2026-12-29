"""Auditable step compliance and accounting for abandoned service exchanges."""

from .archive import lines
from .protocol import OUTPUT, jobs


def compliance(step, ev):
    reason = ""
    if ev["reply"].get("status") == "invalid":
        reason = "工具参数无效、重复读取或预算耗尽。"
    elif ev.get("over"):
        reason = "本次检测的实际保持压深超过 1.50 mm。"
    elif ev["tool"] == "submit" and "decision" in ev["args"]:
        a = ev["args"]
        if a["decision"] == "install":
            if not a["pred_mm"] or a["set_N"] < 1.25:
                reason = "安装需提供正的预测压深及 1.25–3.00 N 装配力。"
        elif a["pred_mm"] or a["set_N"]:
            reason = "退件或转人工时，预测压深和装配力须为零。"
    step.update(compliance=0 if reason else 100, compliance_reason=reason)


def overhead(names):
    plan = {j["slot"]: j for j in jobs()}
    rows = []
    for family in names:
        for d in sorted((OUTPUT / family / "infrastructure").glob("V4-*")):
            slot = d.name[:7]
            meta = plan[slot]
            usage = lines(d / "usage.jsonl")
            log = lines(d / "log.jsonl")
            exc = [e for e in log if e["kind"] == "exchange"]
            assert not any(e["reply"].get("status") == "sealed" for e in exc)
            note = (
                (d / "reason.txt")
                .read_text()
                .strip()
                .split(" ", 2)[2]
                .rsplit(" ", 2)[0]
            )
            reason = {
                "不属于本次尝试的调用标识": "同一响应多动作，旧版校验器中止转发",
                "模型响应未完整结束": "接口流未完整结束",
            }.get(note, note)
            rows.append(
                {
                    "family": family,
                    "slot": slot,
                    "task": meta["task"],
                    "key": meta["key"],
                    "mode": meta["mode"],
                    "reason": reason,
                    "thread": next(
                        (e.get("thread") for e in log if e["kind"] == "start"), None
                    ),
                    "actions": len(exc),
                    "known_requests": len(usage),
                    "known_tokens": sum(x["total"] for x in usage),
                    "known_seconds": round(sum(x["seconds"] for x in usage), 3),
                    "folder": str(d.relative_to(OUTPUT)),
                }
            )
    return rows
