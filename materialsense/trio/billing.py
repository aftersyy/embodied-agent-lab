"""Request measurements stay distinct from scored actions and unscored interruptions."""

from kimi_trial.compare import write_table

from .audit import SOURCES, lines
from .plan import OUTPUT, run


def attach(data, folder=OUTPUT):
    records = []
    extras = []
    recovered = []
    totals = []
    for model, title in data["families"].items():
        inc = []
        for ref, e in data["eps"].items():
            if e["family"] != model:
                continue
            path = SOURCES[model] / ref.split("/", 1)[1]
            trace = run.read(path / "trace.json")
            e["answerCorrect"] = bool(trace["grade"]["answer_correct"])
            if "recovery" in trace:
                src = OUTPUT / model / "sealed-original" / ref.split("/", 1)[1]
                rec = trace["recovery"]
                assert rec["original_trace_sha256"] == run.d.digest(src / "trace.json")
                assert (
                    rec["original_wire_sha256"]
                    == run.d.digest(path / "wire.jsonl")
                    == run.d.digest(src / "wire.jsonl")
                )
                original = run.read(src / "trace.json")
                assert {
                    k: v for k, v in original.items() if k not in ("grade", "status")
                } == {
                    k: v
                    for k, v in trace.items()
                    if k not in ("grade", "status", "recovery")
                }
                e["recovery"] = rec
                recovered.append(
                    dict(ref=ref, tokens=e["tokens"], seconds=e["seconds"], **rec)
                )
            for raw, scored in zip(trace["steps"], e["steps"], strict=True):
                scored["charged"] = raw["cost"]
            if model == "astra":
                continue
            checks = lines(path / "context-checks.jsonl")
            steps = e["steps"]
            for i, (req, c) in enumerate(zip(e["requests"], checks, strict=True)):
                lo = c["own_steps"]
                hi = checks[i + 1]["own_steps"] if i + 1 < len(checks) else len(steps)
                count = hi - lo
                indices = [s["i"] for s in steps[lo:hi]]
                tag = "、".join(map(str, indices)) or (
                    "收尾" if i == len(checks) - 1 else "文字响应"
                )
                req["actions"] = indices
                req["history"] = lo
                for s in steps[lo:hi]:
                    assert "request" not in s
                    s["request"] = i + 1
                records.append(
                    [
                        title,
                        e["level"],
                        e["key"],
                        e["attempt"],
                        i + 1,
                        tag,
                        lo,
                        count,
                        req["images"],
                        req["total"],
                        req["input"],
                        req["cached"],
                        req["output"],
                        req["seconds"],
                        c["thread_sha256"],
                        c["input_sha256"],
                        c["body_sha256"],
                    ]
                )
            assert all(s.get("request") for s in steps)
        if model != "astra":
            for p in (OUTPUT / model / "infrastructure").glob("*/*/*/trace.json"):
                t = run.read(p)
                usage = (
                    lines(p.parent / "usage.jsonl")
                    if (p.parent / "usage.jsonl").exists()
                    else []
                )
                cause = next(
                    (
                        e["reason"]
                        for e in reversed(t["events"])
                        if e["event"] == "infrastructure"
                    ),
                    "运行中断",
                )
                if p.parent.name.endswith("-duplicate"):
                    assert t["steps"][-1]["reply"]["status"] == "sealed"
                    cause = "本机清理异常后重复运行，已采用更早封存的完整提交"
                issue = {
                    "model": model,
                    "level": p.parts[-4],
                    "key": p.parts[-3],
                    "started": t["started"],
                    "requests": len(usage),
                    "tokens": sum(x["total"] for x in usage),
                    "seconds": t["duration"],
                    "reason": cause,
                }
                extras.append(issue)
                inc.append(issue)
        a = data["averages"][model]
        totals.append(
            [
                title,
                a["tokens"],
                a["seconds"],
                len(inc),
                sum(e["tokens"] for e in inc),
                sum(e["seconds"] for e in inc),
                a["tokens"] + sum(e["tokens"] for e in inc),
            ]
        )
    data["checks"]["infrastructure"] = extras
    data["checks"]["recovered"] = recovered
    write_table(
        "request-map.csv",
        [
            "模型",
            "层级",
            "题目",
            "尝试",
            "请求号",
            "对应步骤",
            "本局此前工具数",
            "本次发起工具数",
            "上下文图片数",
            "总Token",
            "输入",
            "其中缓存",
            "输出",
            "接口秒",
            "独立会话指纹",
            "输入指纹",
            "请求体指纹",
        ],
        records,
        folder,
    )
    write_table(
        "infrastructure.csv",
        [
            "模型",
            "层级",
            "题目",
            "时间",
            "有计量的请求",
            "计量Token",
            "耗时秒",
            "暂停原因",
        ],
        [
            [
                data["families"][e["model"]],
                *[
                    e[k]
                    for k in [
                        "level",
                        "key",
                        "started",
                        "requests",
                        "tokens",
                        "seconds",
                        "reason",
                    ]
                ],
            ]
            for e in extras
        ],
        folder,
    )
    write_table(
        "usage.csv",
        [
            "模型",
            "主测Token",
            "主测秒",
            "基础设施中断次数",
            "中断已计量Token",
            "中断耗时秒",
            "已知总Token含中断",
        ],
        totals,
        folder,
    )
