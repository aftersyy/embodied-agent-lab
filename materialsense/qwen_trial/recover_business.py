"""Offline D10 recovery for two already-sealed submissions only.

No provider, worker or turn is started. CLI always dry-runs under /tmp.
recover() and verify_recovered() perform read-only reconstruction and verification.
"""

import json
import math
import re
from pathlib import Path
from tempfile import mkdtemp

from pilot_v4 import audit as judge
from pilot_v4.audit import ensure, same

OUT = Path(__file__).resolve().parents[1] / "output/benchmark/qwen-full"
FILES = ("log.jsonl", "usage.jsonl", "context-checks.jsonl")
# Exact immutable receipt sets, pinned before any reconstruction. Never accept an
# unsubmitted run, later retry, unaudited session, or a replacement action.
PINS = {
    "V4-0791": (
        "c154c2023c6d7abd2556d6ba7926248dbd61447222d7cf52017b025230a3beed",
        "93c9d46902c021943cd2625ad799e1d308cf2926895d58f6c25c8ad0198f3383",
        "9574455f2c3003fdf4ab0ecf0573f89fa4010ddab490879edfaaa56b863d72fc",
    ),
    "V4-0800": (
        "99fd3ea665c9dc0de1c94c8bc60d611fb6aad52af07f129e1d38a88409d79d3d",
        "e09f39f3b7df66fd46cd864cbfea1be1bf32874e8be9a5535268a44f047ae85a",
        "288b723278aa305b95f26fdb2d3ec2fd1348f7419f26b2f8e5e14c2ad1e712fc",
    ),
}
SLOTS = tuple(PINS)
HEX = re.compile("[a-f0-9]{64}")
METERS = {
    "tokens": "total",
    "input_tokens": "input",
    "output_tokens": "output",
    "cached_tokens": "cached",
}


def _read(session, slot):
    ensure(
        slot in PINS and session.name == slot and not session.is_symlink(),
        "recovery_slot",
    )
    evidence = {}
    rows = []
    for name, expected in zip(FILES, PINS[slot], strict=True):
        p = session / name
        ensure(p.is_file() and not p.is_symlink(), "recovery_regular_file")
        raw = p.read_bytes()
        evidence[name] = judge.digest(raw)
        ensure(evidence[name] == expected, "recovery_source_changed")
        rows.append([judge.decode(line) for line in raw.splitlines()])
    return evidence, rows


def _build(row, session):
    slot = row["slot"]
    ensure(row["task"] == "match" and row["mode"] in ("A", "blank"), "recovery_task")
    hashes, (log, usage, gates) = _read(session, slot)
    ensure(len(log) == 3 and len(usage) == 1 and len(gates) == 2, "recovery_shape")
    start, action, error = log
    env = judge.environment(row)
    opening = env.opening()
    judge.verify_public(opening)
    ensure(
        judge.digest(judge.canonical(opening).encode()) == row["protocol"],
        "recovery_opening",
    )
    instructions = judge.instructions(opening)
    thread = start["thread"]
    ensure(HEX.fullmatch(thread), "recovery_thread")
    same(
        start,
        {
            "kind": "start",
            "pinned": judge.compact_digest(instructions),
            "thread": thread,
        },
        "recovery_start",
    )
    same(
        error,
        {"kind": "infrastructure", "reason": "provider HTTP 400"},
        "recovery_error",
    )
    ensure(
        set(action) == {"kind", "tool", "args", "id", "end", "reply", "request"}
        and action["kind"] == "exchange"
        and action["tool"] == "submit"
        and isinstance(action["id"], str)
        and action["id"],
        "recovery_submit",
    )
    output = {"tool": action["tool"], "args": action["args"]}
    raw = json.dumps(output, ensure_ascii=False, allow_nan=False).encode()
    req = judge.request(raw, opening["tools"])
    ensure(req is not None and req["tool"] == "submit", "recovery_contract")
    same(action["request"], req, "recovery_request")
    reply = env.step(req["tool"], req["args"])
    same(action["reply"], reply, "recovery_reply")
    judge.verify_public(reply)
    ensure(env.done and reply["status"] == "sealed", "recovery_not_sealed")
    grade = {k: v for k, v in env.assess().items() if k != "events"}

    # The second *request* passed the local context gate after submit. Its
    # provider call failed; there is no second usage receipt or completed turn.
    u = usage[0]
    ensure(
        (u["model"], u["effort"]) == ("qwen4-max", "xhigh") and u["images"] == 0,
        "recovery_engine",
    )
    for i, g in enumerate(gates):
        for field in ("body_sha256", "input_sha256"):
            ensure(HEX.fullmatch(g[field]), "recovery_digest")
        same(
            g,
            {
                **judge.stamp_fields(instructions),
                "thread_sha256": thread,
                "model": u["model"],
                "effort": u["effort"],
                "accepted": True,
                "request": i + 1,
                "own_steps": i,
                "input_sha256": g["input_sha256"],
                "body_sha256": g["body_sha256"],
            },
            "recovery_context",
        )
    end = action["end"]
    ensure(
        type(end) in (int, float)
        and math.isfinite(end)
        and 0 < u["seconds"] <= end + 0.001,
        "recovery_clock",
    )
    cost = {k: u[v] for k, v in METERS.items()}
    cost["seconds"] = round(end, 5)
    judge.cost_check(cost)
    ensure(cost["tokens"] > 0, "recovery_meter")
    meta = {
        "termination": "recovered_after_seal",
        "turn_completed": None,
        "http_status": 400,
        "cost_scope": "through_seal",
        "unmetered_followup_requests": 1,
    }
    result = {
        "config": {**{k: row[k] for k in ("task", "key", "mode")}, "fault": None},
        "protocol": row["protocol"],
        "sealed": True,
        "grade": grade,
        "transcript": [{"request": action["request"], "reply": action["reply"]}],
        "events": env.events,
        "family": "qwen",
        "slot": slot,
        "opening": opening,
        "steps": [
            {
                "input": {"prompt": instructions["prompt"], "image": False},
                "output": output,
                "cost": {"seconds": cost["seconds"]},
                "call_id": action["id"],
            }
        ],
        "cost": cost,
        "thread": thread,
        "instructions": instructions,
        "started": None,
        "runtime": {
            "thread_sha256": thread,
            "model": u["model"],
            "effort": u["effort"],
        },
        "usage": usage,
        "checks": gates,
        "recovery": meta,
    }
    witness = {
        "slot": slot,
        "source_sha256": hashes,
        "result_sha256": judge.compact_digest(result),
        "protocol": row["protocol"],
        "plan_sha256": judge.PILOT_SHA,
        "judge_manifest_sha256": judge.HASHES_SHA,
        "thread": thread,
        "transcript_sha256": judge.compact_digest(result["transcript"]),
        "grade_sha256": judge.compact_digest(grade),
        "sealed": True,
        "quality": grade["quality"],
        "events_in_order": [
            "start",
            "exchange:submit:sealed",
            "infrastructure:provider HTTP 400",
        ],
        "request_own_steps": [g["own_steps"] for g in gates],
        "usage_receipts": len(usage),
        "seconds_to_seal": end,
        "cost": cost,
        **meta,
        "note": "原始工具提交已封卷，离线裁判逐字段复核。计量截至封卷，只含唯一用量回执。后续请求无用量回执，耗时及费用未知。未记录完整运行时信息、启动时间或成功结束的模型回合。",
    }
    return result, witness


def recover(slot, root=OUT, plan=None):
    """Return (standard task record, separate provenance). Never write to the batch."""
    ensure(slot in PINS, "recovery_unknown_slot")
    row = (judge.load_plan() if plan is None else plan)[slot]
    ensure(row["slot"] == slot, "recovery_plan_slot")
    return _build(row, Path(root) / "pilot" / "sessions" / slot)


def verify_recovered(r, row, session, witness):
    """Rebuild directly from pinned source logs. The caller adds trace_sha256."""
    frozen = judge.load_plan()[row["slot"]]
    same(row, frozen, "recovery_plan_mismatch")
    expected, proof = _build(frozen, Path(session))
    same(r, expected, "recovery_result_mismatch")
    same(witness, proof, "recovery_witness_mismatch")
    return {
        "steps": len(r["steps"]),
        "tokens": r["cost"]["tokens"],
        "sealed": int(r["sealed"]),
        "thread": r["thread"],
        "config_sha256": r["protocol"],
        "gates": len(r["checks"]),
        "passed": bool(r["grade"]["quality"]),
        "seconds": r["cost"]["seconds"],
        "termination": "recovered_after_seal",
    }


def main():
    # CLI is intentionally a dry run only. No option writes into original results.
    dest = Path(mkdtemp(prefix="qwen-sealed-", dir="/tmp"))
    plan = judge.load_plan()
    notes = ["# 已封卷 D10 工单离线恢复核验", "", "临时结果，未发布到正式目录。", ""]
    for slot in SLOTS:
        r, w = recover(slot, plan=plan)
        files = []
        for sub, obj in [("runs", r), ("recovery", w)]:
            p = dest / "pilot" / sub / (slot + ".json")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                encoding="utf-8",
            )
            files.append(judge.decode(p.read_bytes()))
        info = verify_recovered(
            files[0], plan[slot], OUT / "pilot" / "sessions" / slot, files[1]
        )
        c, g = r["cost"], r["grade"]
        notes.append(
            f"- {slot}，{g['key']}，{g['mode']}。提交 {g['answer']}，裁判目标 {g['expected']}，合规通过 {int(info['passed'])}。输入 {c['input_tokens']}，含缓存 {c['cached_tokens']}，输出 {c['output_tokens']}，合计 {c['tokens']} Token，封卷耗时 {c['seconds']} 秒。"
        )
    notes.extend(
        [
            "",
            w["note"],
            "",
            "两单均有两条本地请求校验戳，首条引用 0 个本局动作，第二条引用 1 个。第二次请求收到 HTTP 400，不补记成功回合或用量。原始三份 JSONL 按文件校验 SHA-256，核对冻结计划、题面、协议、提交及回执，重放判分。结果与旁证写入临时目录后读回复核。",
        ]
    )
    (dest / "核验说明.md").write_text("\n".join(notes) + "\n", encoding="utf-8")
    print(dest)


if __name__ == "__main__":
    main()
