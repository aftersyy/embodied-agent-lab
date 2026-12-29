"""Rebuild the offline comparison and public tool replay from completed records.

Run from tactile_lab with python -m qwen_trial.dashboard. No online clients,
live logs, model messages or provider response objects are needed.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path

from d5_goals import bank
from d5_goals.analysis import analyze
from materials_v2.spec import NAMES as TASKS
from materials_v2.spec import make
from pilot_v4.score import annotate
from trio.score_ext import episode

ARCHIVE = Path(__file__).resolve().parent.parent / "output/benchmark"
OUT = ARCHIVE / "qwen-full"
NAMES = {
    "astra": "GPT-6.3 Astra High",
    "kimi": "Kimi K3.1 Pro High",
    "deepseek": "DeepSeek V4.1 Flash 1214 Max",
    "qwen": "Qwen4-Max XHigh",
}
OPENING = ("prompt", "base", "developer", "tools")
COST = ("tokens", "input_tokens", "output_tokens", "cached_tokens", "seconds")
LABEL = {
    "new": "新版 D5",
    "base": "基础 D1–D7",
    "assembly": "D9 装配",
    "match": "D10 签样",
}
ACTIONS = {
    "A": "固定读数",
    "B": "主动取证",
    "drift": "一次偏移",
    "masked": "屏蔽读数",
    "blank": "缺失签样",
}
BASE = make()
NEW = bank()
BOARD = ARCHIVE / "v4/assembly/board.jpg"
BOARD_DIGEST = (
    hashlib.sha256(BOARD.read_bytes()).hexdigest() if BOARD.is_file() else None
)


def compact(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def clean(v):
    """Whitelist is applied in the adapters. Reject accidental metadata inside public fields."""
    s = compact(v)
    if re.search(
        r'(?i)"(?:authorization|api[_-]?key|headers|reasoning(?:_content)?|chain_of_thought|thinking|encrypted_content|access_token|thread|call_id)"\s*:|bearer\s+\S+|\bsk-[a-zA-Z0-9_-]{14,}|/Users/|data:image/.{2,6};base64,',
        s,
    ):
        raise ValueError("公开回放包含非公开字段，已停止导出")


def media(folder, name):
    if not name:
        return None
    p = (folder / name).resolve()
    if (
        not p.is_relative_to(ARCHIVE)
        or not p.is_file()
        or p.suffix.lower() not in (".jpg", ".jpeg", ".webp", ".png", ".mp4", ".webm")
    ):
        return None
    return os.path.relpath(p, OUT)


def completion(row, sealed):
    """An ended turn can fail before submit, even before any tool call."""
    row["submitted"] = bool(sealed)
    if sealed:
        return row
    if row["passed"]:
        raise ValueError("未提交的会话不能计为通过")
    row["answer"] = None
    if not row["steps"]:
        row["reason"] = "会话正常结束，未调用工具且未提交"
    else:
        evidence = row.get("reason")
        row["reason"] = f"操作后未提交，已调用 {len(row['steps'])} 次工具"
        if evidence:
            row["reason"] += "。" + evidence
    return row


def base(family, level, case, trace, path):
    cfg = trace["config"]
    score = episode(f"{level}/{case}/{path.parent.name}", BASE[case], trace)
    grade = trace["grade"]
    steps = []
    last = 0.0
    for s in score["steps"]:
        end = s["end"]
        why, notes = [], list(s["notes"])
        for m in s["marks"]:
            loss = m["localLoss"]
            text = (
                f"{m['code']} · "
                + (f"扣 {loss:.2f} 分 · " if loss > 0 else "")
                + m["why"]
            )
            (why if loss > 0 else notes).append(text)
        steps.append(
            {
                "tool": s["tool"],
                "args": s["args"],
                "reply": s["reply"],
                "title": s["title"],
                "score": round(s["score"], 8),
                "why": why,
                "note": " ".join(notes),
                "parts": s["marks"],
                "seconds": round(max(0, end - last), 3),
                "image": media(path.parent, s.get("jpg")),
                "video": media(path.parent, s.get("video")),
            }
        )
        last = end
    return dict(
        family=family,
        variant="base",
        level=level,
        case=case,
        goal=case[:2],
        budget=score["budget"],
        passed=bool(score["ok"]),
        hit=bool(grade["answer_correct"]),
        safe=not score["unsafe"],
        legal=not score["invalid"],
        expected=score["expected"],
        answer=score["answer"],
        reason=score["reason"],
        **{k: cfg[k] for k in OPENING},
        board=media(path.parent, cfg.get("board")),
        tokens=score["tokens"],
        input_tokens=score["input"],
        output_tokens=score["output"],
        cached_tokens=score["cached"],
        seconds=score["seconds"],
        steps=steps,
    )


def goals(family, level, case, trace, path):
    r = analyze(NEW[case], trace, family, "new", path)
    r["board"] = media(path.parent, r["board"])
    for s in r["steps"]:
        if s["score"] is None or s["score"] == 100:
            s["note"], s["why"] = s["why"], []
        for k in ("image", "video"):
            s[k] = media(path.parent, s[k])
    return r


def pilot(family, r):
    c, g, inst = r["config"], r["grade"], r["instructions"]
    level, case, variant = c["mode"], c["key"], c["task"]
    steps = []
    for item, entry, mark in zip(r["steps"], r["transcript"], annotate(r), strict=True):
        req = item["output"] if isinstance(item["output"], dict) else {}
        # Invalid free-form model messages are never included in this tool-only replay.
        steps.append(
            dict(
                tool=req.get("tool", "invalid"),
                args=req.get("args", {}),
                reply=entry["reply"],
                seconds=item["cost"].get("seconds"),
                **mark,
            )
        )
    legal = (
        g["legal"]
        if variant == "assembly"
        else not any(s["reply"]["status"] == "invalid" for s in steps)
    )
    why = list(dict.fromkeys(msg for s in steps for msg in s["why"]))
    reason = "、".join(why) or (
        "满足本局合规要求" if g["quality"] else "本局未通过，详见步骤复核"
    )
    if not r["sealed"]:
        # The historical annotation assumes all unsealed turns hit the call
        # limit. A model can also finish of its own accord before that limit.
        if steps:
            steps[-1]["note"] = steps[-1]["note"].removesuffix(
                "达到调用上限，未提交，原裁判判本局失败。"
            )
        if not g.get("safe", 1):
            why.append("试压越界")
        reason = "、".join(why)
    elif level == "blank":
        reason = "签样被屏蔽，原始命中仅作对照，不代表具备匹配证据。"
    board = (
        media(BOARD.parent, BOARD.name)
        if BOARD_DIGEST and inst.get("board_digest") == BOARD_DIGEST
        else None
    )
    row = dict(
        attempt=1,
        slot=r["slot"],
        family=family,
        variant=variant,
        level=level,
        case=case,
        goal=ACTIONS[level],
        budget=None,
        passed=bool(g["quality"]),
        hit=bool(g["hit"]),
        legal=bool(legal),
        safe=bool(g["safe"]) if "safe" in g else None,
        trust=(1 - g["brier"]) if g.get("brier") is not None else None,
        whether=bool(g["whether"]) if g.get("whether") is not None else None,
        expected=g["expected"],
        answer=g.get("decision", g.get("answer")),
        reason=reason,
        **{k: inst[k] for k in OPENING},
        board=board,
        **{k: r["cost"].get(k) for k in COST},
        steps=steps,
    )
    return completion(row, r["sealed"])


def note_recovery(row):
    message="工具已封存答案，随后接口报错。按封存记录离线复核，耗时截至提交，Token 仅计已返回的用量。"
    row["reason"]+="。"+message
    if row["steps"]:
        step=row["steps"][-1]
        step["note"]=(step.get("note") or "")+" "+message
    row["recovered_after_seal"]=True
    return row

def collect():
    out = []
    for f in NAMES:
        newroot = OUT / "goals/raw" if f == "qwen" else ARCHIVE / "d5-goals" / f / "raw"
        oldroot = (
            OUT / "base/raw"
            if f == "qwen"
            else ARCHIVE / ("v2-astra-high" if f == "astra" else f"trio-full/{f}/raw")
        )
        for get, source, cases in ((goals, newroot, NEW), (base, oldroot, BASE)):
            for level in ("L1", "L2", "L3"):
                for case in cases:
                    for attempt in range(1, 4 if get is base else 2):
                        p = source / level / case / str(attempt) / "trace.json"
                        if not p.is_file():
                            break
                        try:
                            trace = json.loads(p.read_bytes())
                        except json.JSONDecodeError:
                            if f == "qwen":
                                break
                            raise
                        if trace.get("status") != "done":
                            break
                        if (trace["runtime"]["case"], trace["runtime"]["level"]) != (
                            case,
                            level,
                        ):
                            raise ValueError(f"任务档案与路径不一致 {f}/{level}/{case}")
                        row = get(f, level, case, trace, p)
                        if f=="qwen" and trace.get("recovery"):note_recovery(row)
                        row["attempt"] = attempt
                        out.append(completion(row, trace["grade"]["submitted"] is not None))
                        if row["passed"]:
                            break
        root = OUT / "pilot" if f == "qwen" else ARCHIVE / "v4-trio" / f
        for p in sorted((root / "runs").glob("V4-????.json")):
            try:
                r = json.loads(p.read_bytes())
            except json.JSONDecodeError:
                if f == "qwen":
                    continue
                raise
            if "grade" not in r or "cost" not in r:
                continue
            if r["family"] != f:
                raise ValueError("模型名称与目录不符")
            row=pilot(f,r)
            if f=="qwen" and (root/"recovery"/(r["slot"]+".json")).is_file():note_recovery(row)
            out.append(row)
    ids = [
        (x["family"], x["variant"], x["level"], x["case"], x["attempt"]) for x in out
    ]
    if len(set(ids)) != len(ids):
        raise ValueError("存在重复模型、条件、工单和轮次")
    for r in out:
        clean(r)
    return out


def spreadsheet(v):
    if isinstance(v, (dict, list, tuple)):
        v = compact(v)
    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + v
    return v


def step_csv(rows):
    stream = io.StringIO(newline="")
    w = csv.writer(stream)
    w.writerow(
        (
            "模型",
            "任务集",
            "层级或条件",
            "题号",
            "业务工单编号",
            "用途",
            "轮次",
            "步骤",
            "本步新增公开输入",
            "输入图像路径",
            "工具",
            "参数与公开依据",
            "设备回执",
            "返回图像路径",
            "回放视频路径",
            "单步分",
            "扣分",
            "扣分原因",
            "说明",
            "评分细项",
            "步骤间隔秒",
            "整局合规通过",
            "整局Token（请勿跨步骤累加）",
            "整局输入Token",
            "整局输出Token",
            "整局缓存Token",
            "整局耗时秒",
            "记录类型",
            "是否提交",
            "整局判定说明",
            "回放锚点",
        )
    )
    for r in rows:
        opening = {k: r[k] for k in OPENING}
        image = r["board"]
        # The zero row is an episode record only. Never add it to the action
        # list or populate a pseudo-call, score, deduction, or step duration.
        records = enumerate(r["steps"], 1) if r["steps"] else [(0, {})]
        for i, s in records:
            why = s.get("why")
            if isinstance(why, list):
                why = " / ".join(why)
            score = s.get("score")
            url = (
                "index.html#"
                + "/".join(r[k] for k in ("variant", "family", "level", "case"))
                + (f"/try{r['attempt']}" if r["attempt"] > 1 else "")
                + (f"/{i}" if i else "")
            )
            fields = (
                NAMES[r["family"]],
                LABEL[r["variant"]],
                r["level"],
                r["case"],
                r.get("slot"),
                r["goal"],
                r["attempt"],
                i,
                opening,
                image,
                s.get("tool"),
                s.get("args"),
                s.get("reply"),
                s.get("image"),
                s.get("video"),
                score,
                None if score is None else round(100 - score, 8),
                why,
                s.get("note") if i else r["reason"],
                s.get("parts"),
                s.get("seconds"),
                int(r["passed"]),
                *(r[k] for k in COST),
                "工具调用" if i else "会话记录（无工具调用）",
                "是" if r["submitted"] else "否",
                r["reason"],
                url,
            )
            w.writerow([spreadsheet(v) for v in fields])
            opening = s.get("reply")
            image = s.get("image")
    return stream.getvalue()


def write(name, text):
    with tempfile.NamedTemporaryFile(
        "w", dir=OUT, encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(text)
    os.replace(tmp.name, OUT / name)


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = collect()
    data = {
        "rows": rows,
        "names": NAMES,
        "labels": LABEL,
        "tasks": TASKS,
        "modes": ACTIONS,
        "counts": Counter(c[:2] for c in BASE),
    }
    payload = compact(data).replace("<", r"\u003c").replace(">", r"\u003e")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    assert template.count("<!--D5_DATA-->") == 1
    html = template.replace("<!--D5_DATA-->", f"<script>window.D5={payload};</script>")
    links = (
        ("四模型对比报告.md", "对比报告"),
        ("四模型任务完成明细-按任务与条件.csv", "任务汇总"),
        ("四模型层级汇总.csv", "层级对比"),
        ("四模型新版D5六维诊断.csv", "D5 六维"),
        ("四模型逐组明细.csv", "逐组明细"),
        ("基础任务过程分.csv", "基础过程分"),
        ("百炼用量核对.csv", "百炼用量"),
    )
    html = html.replace(
        "<!--DOWNLOADS-->",
        "".join(
            f'<a download href="{file}">{text} ↓</a>'
            for file, text in links
            if (OUT / file).is_file()
        ),
    )
    if (OUT/"report.html").is_file():
        html=html.replace('<nav><a href="#overview">','<nav><a href="report.html">报告</a><a href="#overview">')
    write("steps.csv", "\ufeff" + step_csv(rows))
    write("index.html", html)
    print(
        "Episodes",
        dict(Counter(r["family"] for r in rows)),
        "steps",
        sum(len(r["steps"]) for r in rows),
    )


if __name__ == "__main__":
    build()
