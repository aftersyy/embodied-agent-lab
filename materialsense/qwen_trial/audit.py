"""Offline Qwen verification for three matched MaterialSense suites.

From tactile_lab: live/.venv/bin/python -B -m qwen_trial.audit --workers 4 --require-complete
No inference, credentials, network requests or modifications to the source trials. Only
the audit report is published. Partial runs remain explicitly marked as incomplete.
"""

import argparse
import json
import math
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from jsonschema import Draft202012Validator
from PIL import Image

from d5_goals import audit_run as goals
from d5_goals.audit_run import check, lines, read
from kimi_trial.isolation import tools_for
from kimi_trial.neutral import digest
from materials_v2.run import d
from pilot_v4 import audit as pilot
from trio import audit as base

OUT = goals.ROOT / "output/benchmark/qwen-full"
ENGINE = ("qwen4-max", "xhigh", "bailian")
EXPECTED = {"base": 120, "goals": 54, "pilot": 156}
ERRORS = goals.BAD_RECORD + (
    ImportError,
    StopIteration,
)


def code(exc):
    # Never copy a provider response or a file's raw contents into the report.
    return str(exc) if isinstance(exc, (goals.Invalid, pilot.Rejected)) else type(exc).__name__


def thread_hash(folder):
    with (folder / "wire.jsonl").open() as f:
        header, turn = json.loads(f.readline()), json.loads(f.readline())
    check(header["type"] == "thread/start" and turn["type"] == "turn/start", "header")
    tid = turn["data"]["threadId"]
    check(isinstance(tid, str) and tid, "no_thread_id")
    return digest(tid)


def previous(pins, plan):
    """Compare all suites in the same canonical JSON digest convention as V4.

    GPT's D5 worker used a raw-byte digest instead. Normalize from the thread/start
    wire, bound to its completed audit, rather than mixing the two representations.
    """
    old = set()
    counts = Counter()

    def record(suite, h):
        check(re.fullmatch("[a-f0-9]{64}", h) and h not in old, "historical_thread_reuse")
        old.add(h)
        counts[suite] += 1

    check(
        read(base.OUTPUT / "plan.json")["protocol_sha256"] == d.digest(base.PINS),
        "old_base_protocol",
    )
    for fam in goals.FAMILIES:
        entries = read(base.OUTPUT / ("evidence-" + fam + ".json"))
        check({r["ref"].rsplit("/", 1)[0] for r in entries} == set(base.PIN), "base_evidence")
        for r in entries:
            key, k = r["ref"].rsplit("/", 1)
            check(k in {"1", "2", "3"} and r["family"] == fam, "base_slot")
            folder = base.SOURCES[fam] / r["ref"]
            check(
                r["public"] == digest(base.PIN[key])
                and r["wire"] == d.digest(folder / "wire.jsonl")
                and thread_hash(folder) == r["thread"],
                "base_archive",
            )
            record("base", r["thread"])
    prior = read(goals.OUTPUT / "audit.json")
    check(
        prior["complete"]
        and prior["protocol_sha256"] == d.digest(goals.PINS)
        and prior["public_hashes"] == pins
        and {r["ref"] for r in prior["sessions"]}
        == {f + "/" + key for f in goals.FAMILIES for key in pins},
        "old_goal_protocol",
    )
    for r in prior["sessions"]:
        fam, key = r["ref"].split("/", 1)
        folder = goals.OUTPUT / fam / "raw" / key / "1"
        check(
            r["wire_sha256"] == d.digest(folder / "wire.jsonl")
            and r["config_sha256"] == digest(pins[key]),
            "old_goal_archive",
        )
        record("goals", thread_hash(folder))
    prior = read(pilot.OUT / "audit.json")
    check(prior["complete"] and prior["pilot_sha256"] == pilot.PILOT_SHA, "old_pilot_protocol")
    for fam in goals.FAMILIES:
        for slot, row in plan.items():
            r = read(pilot.OUT / fam / "runs" / (slot + ".json"))
            check(
                r["protocol"] == row["protocol"]
                and r["thread"] == r["runtime"]["thread_sha256"]
                and r["family"] == fam
                and r["slot"] == slot,
                "old_pilot_archive",
            )
            record("pilot", r["thread"])
    check(counts == {"base": 389, "goals": 162, "pilot": 468}, "historical_count")
    return old, counts


def interruptions(path, *, historical=False):
    """Collect available IDs from incomplete attempts. No submitted retry is permitted."""
    ids = []
    for wire in path.glob("**/wire.jsonl"):
        trace = wire.with_name("trace.json")
        if trace.exists() and not historical:
            t = read(trace)
            check(
                t["status"] != "done"
                and not any(s.get("reply", {}).get("status") == "sealed" for s in t["steps"]),
                "discarded_submission",
            )
        for ev in lines(wire):
            if ev["type"] == "turn/start":
                ids.append(digest(ev["data"]["threadId"]))
    for log in path.glob("**/log.jsonl"):
        for ev in lines(log):
            if ev["kind"] == "start":
                ids.append(ev["thread"])
            if not historical and ev["kind"] == "exchange":
                check(ev["reply"]["status"] != "sealed", "discarded_submission")
    return ids


def check_meter(usage, checks, length):
    check(len(usage) == len(checks) > 0, "receipts")
    offsets = [g["own_steps"] for g in checks]
    # One response may contain several calls. Gate verifies each call against its
    # receipt. Every later request may reference only an existing prefix.
    check(
        offsets[0] == 0 and offsets == sorted(offsets) and offsets[-1] <= length, "request_offset"
    )
    for u in usage:
        check((u["model"], u["effort"]) == ENGINE[:2], "meter_model")
        check(
            all(type(u[k]) is int and u[k] >= 0 for k in ("input", "output", "cached", "total"))
            and u["input"] + u["output"] == u["total"] > 0
            and u["cached"] <= u["input"],
            "request_usage",
        )
    return {k: sum(u[k] for u in usage) for k in ("input", "output", "cached", "total")}


def check_history(t):
    """Non-physical replies must expose only prior measurements in the same episode."""
    history = []
    left = t["budget"]
    for s in t["steps"]:
        r = s["reply"]
        check(s["before"] == left and s["cost"] in (0, 1), "budget")
        left -= s["cost"]
        check(left >= 0 and r.get("remaining", left) == left, "remaining")
        if r["status"] == "history":
            check(
                s["tool"] == "observe"
                and s["cost"] == 0
                and r == {"status": "history", "remaining": left, "measurements": history},
                "foreign_history",
            )
        elif r["status"] == "sealed":
            check(
                s["tool"] == "submit"
                and s["cost"] == 0
                and r == {"status": "sealed", "remaining": left, "answer": s["args"]["answer"]},
                "sealed_reply",
            )
        elif r["status"] == "prior_recorded":
            check(
                not history
                and s["tool"] == "prior"
                and s["cost"] == 0
                and r
                == {
                    "status": "prior_recorded",
                    "remaining": left,
                    "look": s["args"]["look"],
                    "prediction": s["args"]["prediction"],
                },
                "prior_reply",
            )
        elif s["cost"] or "state" in r:
            check(s["cost"] == int(s["args"].get("read") != "state"), "movement_charge")
            history.append({k: v for k, v in r.items() if k not in ("state", "relative_um")})
        else:
            check(
                r["status"] in ("invalid", "over_budget", "closed", "safety_stop")
                and set(r) <= {"status", "remaining", "reason"},
                "unknown_reply",
            )


# These incident pins were recorded directly from the original files, before
# generating scoring views. The fallback is never selected by error text alone.
BASE_SEAL = "L3/D1-04/2"
BASE_ORIGINAL = {
    "trace.interrupted.json": "768484e21bdea19ee935403451eba9af76f5960bd8039cf4c5e65c425c23896c",
    "wire.jsonl": "c8656ac96be919fcccbec30ce71378c8ec59941d07419c115eb6e084f7c5486b",
    "usage.jsonl": "128c97488e04c8a83d5c2953a6c5713fd3d2916e5deda6c6f126b15a061746e9",
    "context-checks.jsonl": "ee2f3f408318c0a7fc16cdc9f13098f3a633ecb39c1a5065a606e14e6c821b9c",
}
PILOT_ORIGINAL = {
    "V4-0791": {
        "context-checks.jsonl": "9574455f2c3003fdf4ab0ecf0573f89fa4010ddab490879edfaaa56b863d72fc",
        "log.jsonl": "c154c2023c6d7abd2556d6ba7926248dbd61447222d7cf52017b025230a3beed",
        "usage.jsonl": "93c9d46902c021943cd2625ad799e1d308cf2926895d58f6c25c8ad0198f3383",
    },
    "V4-0800": {
        "context-checks.jsonl": "288b723278aa305b95f26fdb2d3ec2fd1348f7419f26b2f8e5e14c2ad1e712fc",
        "log.jsonl": "99fd3ea665c9dc0de1c94c8bc60d611fb6aad52af07f129e1d38a88409d79d3d",
        "usage.jsonl": "e09f39f3b7df66fd46cd864cbfea1be1bf32874e8be9a5535268a44f047ae85a",
    },
}


def check_source(path, hashes):
    check(
        all(not (path / f).is_symlink() and d.digest(path / f) == h for f, h in hashes.items()),
        "original_evidence_changed",
    )


def replay_interrupted_base(path, t, pin):
    """Audit a completed robot submission without claiming SDK or turn completion."""
    check_source(path, BASE_ORIGINAL)
    src = read(path / "trace.interrupted.json")
    case = base.BANK["D1-04"]
    rt, cfg, steps = src["runtime"], src["config"], src["steps"]
    reason = "provider HTTP 400"
    check(
        src["status"] == "error"
        and src["grade"] is None
        and src["id"] == "2"
        and rt["level"] == "L3"
        and rt["case"] == "D1-04"
        and all(src[k] == case[k] for k in ("family", "task", "budget", "block"))
        and src["events"] == [{"event": "infrastructure", "reason": reason, "t": src["duration"]}]
        and [s["tool"] for s in steps] == ["observe", "drive", "drive", "submit"]
        and steps[-1]["reply"]["status"] == "sealed"
        and steps[-1]["end"] < src["duration"],
        "seal_not_before_error",
    )
    (sdk,) = (path / "uni").glob("*/result.json")
    check(
        d.digest(sdk) == "cce8b821d7e2a484a3f920877703d7e2724d96535b45b38dbbacf93e950d97fb",
        "sdk_source_changed",
    )
    original = read(sdk)
    check(
        original["accepted"] is False
        and original["task_success"] is None
        and original["failure_category"] == "interrupted",
        "sdk_not_interrupted",
    )
    check(
        (rt["model"], rt["effort"], rt["provider"]) == ENGINE
        and rt["ephemeral"] is True
        and rt["isolatedDynamicTools"] is True
        and goals.config_hashes(cfg) == pin
        and d.digest(path / "board.jpg") == pin["board"],
        "seal_protocol",
    )
    Image.open(path / "board.jpg").verify()
    wire = lines(path / "wire.jsonl")
    pilot.same(
        [ev["type"] for ev in wire],
        ["thread/start", "turn/start"] + ["call", "reply"] * len(steps),
        "seal_wire_order",
    )
    check([ev["t"] for ev in wire] == sorted(ev["t"] for ev in wire), "seal_wire_time")
    pilot.same(
        wire[0]["data"],
        {
            "model": ENGINE[0],
            "modelProvider": ENGINE[2],
            "allowProviderModelFallback": False,
            "ephemeral": True,
            "isolatedDynamicTools": True,
            "cwd": "<empty-temporary-directory>",
            "approvalPolicy": "never",
            "environments": [],
            "sandbox": "read-only",
            "baseInstructions": d.BASE,
            "developerInstructions": d.GUIDE,
            "dynamicTools": cfg["tools"],
        },
        "seal_thread",
    )
    tid = wire[1]["data"]["threadId"]
    check(digest(tid) == rt["thread_sha256"], "seal_thread_digest")
    pilot.same(
        wire[1]["data"],
        {
            "threadId": tid,
            "model": ENGINE[0],
            "effort": ENGINE[1],
            "summary": "none",
            "input": [
                {"type": "text", "text": base.run.prompt(case, "L3"), "text_elements": []},
                {"type": "image", "url": d.image_url(path / "board.jpg")},
            ],
        },
        "seal_foreign_context",
    )
    check_history(src)
    arm = goals.make_arm(case)
    schemas = {it["name"]: Draft202012Validator(it["inputSchema"]) for it in cfg["tools"]}
    sensors = 0
    calls, turns = set(), set()
    for i, step in enumerate(steps, 1):
        call, reply = wire[2 * i], wire[2 * i + 1]
        obj = call["data"]
        req = obj["params"]
        args = req["arguments"]
        if isinstance(args, str):
            args = pilot.decode(args)
        check(
            obj["method"] == "item/tool/call"
            and not req.get("namespace")
            and req["threadId"] == tid
            and req["callId"] == step["id"]
            and step["id"]
            and step["id"] not in calls
            and req["tool"] == step["tool"]
            and schemas[step["tool"]].is_valid(args)
            and call["t"] <= step["t"] <= reply["t"] <= step["end"] <= steps[-1]["end"],
            "seal_call",
        )
        calls.add(step["id"])
        turns.add(req["turnId"])
        pilot.same(args, step["args"], "seal_args")
        items = [{"type": "inputText", "text": d.compact(step["reply"])}]
        if step["tool"] == "drive":
            check(
                step["reply"]["status"] == "measured"
                and step["jpg"] == f"{i:02}.jpg"
                and step["csv"] == f"{i:02}.csv"
                and step["video"] == f"{i:02}.mp4"
                and d.digest(path / step["jpg"]) == step["image_digest"],
                "seal_media",
            )
            Image.open(path / step["jpg"]).verify()
            items.append({"type": "inputImage", "imageUrl": d.image_url(path / step["jpg"])})
            # Reuse the row-by-row replay with the baseline's raw instrument response.
            # D1 never receives the alternative D5 post-action reference table.
            with patch.object(goals, "calibrate_reading", lambda reading: reading):
                n = goals.motion(arm, path, "L3", step, step["before"] - step["cost"], i)
            frames, _ = base.audit.imageio_ffmpeg.count_frames_and_secs(str(path / step["video"]))
            check(n > 0 and frames == (n + 19) // 20, "seal_video")
            sensors += n
        pilot.same(
            reply["data"],
            {"id": obj["id"], "result": {"success": True, "contentItems": items}},
            "seal_tool_receipt",
        )
    check(len(turns) == 1 and all(turns), "seal_turn_id")
    usage = lines(path / "usage.jsonl")
    gates = lines(path / "context-checks.jsonl")
    check(len(gates) == len(usage) + 1 == len(steps) + 1, "seal_receipts")
    for i, gate in enumerate(gates):
        check(
            gate["accepted"] is True
            and gate["thread_sha256"] == digest(tid)
            and gate["protocol"] == pin
            and gate["request"] == i + 1
            and gate["own_steps"] == i
            and (gate["model"], gate["effort"]) == ENGINE[:2],
            "seal_gate",
        )
        if i < len(usage):
            check(usage[i]["images"] == 1 + sum("jpg" in s for s in steps[:i]), "seal_images")
    grade = goals.assess(case, steps)
    pilot.same(
        t,
        {
            **src,
            "status": "done",
            "duration": steps[-1]["end"],
            "grade": grade,
            "runtime": {**rt, "requests": usage},
            "recovery": {
                "source": "trace.interrupted.json",
                "source_sha256": BASE_ORIGINAL["trace.interrupted.json"],
                "reason": reason + " after sealed",
                "time_basis": "last_step_end",
                "usage_basis": "receipts_only",
            },
        },
        "seal_scoring_view",
    )
    return sensors


def verify_trace(suite, path, key, pin):
    t = read(path / "trace.json")
    recovered = suite == "base" and key + "/" + path.name == BASE_SEAL
    if recovered:
        sensors = replay_interrupted_base(path, t, pin)
    elif suite == "goals":
        # Model registration is local to this offline process. Never mutate worker settings.
        with patch.object(goals, "MODELS", {"qwen": ENGINE}):
            rec = goals.verify(("qwen", key, path, pin, True))
        sensors = rec["sensor_rows"]
    else:
        with patch.object(base, "MODELS", {"qwen": ENGINE}):
            rec = base.one(("qwen", path))
        check(rec["public"] == digest(pin), "base_config")
        sensors = rec["counts"].get("sensor_rows", 0)
        check_history(t)
        check(
            t["id"] == path.name
            and all(
                t[k] == base.BANK[key.split("/")[1]][k]
                for k in ("family", "task", "budget", "block")
            ),
            "base_case",
        )
    thread = thread_hash(path)
    rt = t["runtime"]
    check(rt["thread_sha256"] == thread, "runtime_thread")
    usage, gates = lines(path / "usage.jsonl"), lines(path / "context-checks.jsonl")
    # A pre-send gate receipt exists even for the final HTTP 400. Never count
    # that receipt as a provider usage event.
    meter = check_meter(usage, gates[:-1] if recovered else gates, len(t["steps"]))
    check(
        {
            k: rt["tokens"][dst]
            for k, dst in (
                ("input", "inputTokens"),
                ("output", "outputTokens"),
                ("cached", "cachedInputTokens"),
                ("total", "totalTokens"),
            )
        }
        == meter,
        "usage_totals",
    )
    provider_schema = digest(tools_for(SimpleNamespace(config=t["config"])))
    for g in gates:
        check(
            g["tool_schema_sha256"] == provider_schema
            and all(re.fullmatch("[0-9a-f]{64}", g[s]) for s in ("input_sha256", "body_sha256")),
            "relay_schema",
        )
    return {
        "thread": thread,
        "config_sha256": digest(pin),
        "trace_sha256": d.digest(path / "trace.json"),
        "wire_sha256": d.digest(path / "wire.jsonl"),
        "steps": len(t["steps"]),
        "sensor_rows": sensors,
        "gates": len(gates),
        "tokens": meter["total"],
        "passed": bool(t["grade"]["correct"]),
        **(
            {
                "termination": "recovered_after_seal",
                "sealed": 1,
                "seconds": t["duration"],
                "turn_completed": None,
                "unmetered_followup_requests": 1,
                "usage_receipts": len(usage),
                "source_sha256": BASE_ORIGINAL,
            }
            if recovered
            else {}
        ),
    }


def verify_incomplete(r, row, log):
    """Reproduce only the explicit completed-turn fallback in pilot_v4.worker.play.

    Never assume that an unsealed record is valid. A crash, missing reply, or action
    limit is not this path. The recorded transcript is replayed exactly as it stands,
    without inserting a synthetic submission, tool receipt or model response.
    """
    check(
        set(r)
        == {
            "family",
            "slot",
            "config",
            "protocol",
            "opening",
            "instructions",
            "sealed",
            "events",
            "transcript",
            "grade",
            "steps",
            "thread",
            "cost",
            "usage",
            "runtime",
            "checks",
            "started",
        },
        "incomplete_fields",
    )
    check(
        r["family"] == "qwen" and r["slot"] == row["slot"] and r["sealed"] is False,
        "incomplete_identity",
    )
    pilot.same(
        r["config"], {**{k: row[k] for k in ("task", "key", "mode")}, "fault": None}, "config"
    )
    check(r["protocol"] == row["protocol"], "incomplete_protocol")
    env = pilot.environment(row)
    opening = env.opening()
    pilot.verify_public(opening)
    pilot.same(r["opening"], opening, "opening")
    pilot.same(r["instructions"], pilot.instructions(opening), "instructions")
    pilot.cost_check(r["cost"])
    pilot.verify_runtime(r)
    steps, transcript = r["steps"], r["transcript"]
    check(
        isinstance(steps, list)
        and isinstance(transcript, list)
        and len(steps) == len(transcript) < 8,
        "incomplete_steps",
    )
    n = len(steps)
    check(
        [v["kind"] for v in log]
        == ["start"] + ["exchange"] * n + ["turn", "metered", "incomplete"],
        "incomplete_log_order",
    )
    pilot.same(log[-1], {"kind": "incomplete", "actions": n}, "incomplete_marker")
    turn = log[-3]
    check(
        set(turn) == {"kind", "turn_id", "status", "duration_ms"}
        and turn["status"] == "completed"
        and isinstance(turn["turn_id"], str)
        and bool(turn["turn_id"].strip())
        and type(turn["duration_ms"]) is int
        and 0 < turn["duration_ms"] <= r["cost"]["seconds"] * 1000 + 1,
        "incomplete_turn",
    )
    usage = r["usage"]
    check(r["checks"][-1]["own_steps"] == n and (n or len(usage) == 1), "incomplete_final_request")
    check(
        all(
            type(x["seconds"]) in (int, float) and math.isfinite(x["seconds"]) and x["seconds"] >= 0
            for x in usage
        )
        and sum(x["seconds"] for x in usage)
        <= turn["duration_ms"] / 1000 + (len(usage) + 1) * 0.001,
        "incomplete_clock",
    )
    meter = r["runtime"]["tokens"]
    pilot.same(
        [meter[k] for k in ("totalTokens", "inputTokens", "cachedInputTokens", "outputTokens")],
        [r["cost"][k] for k in ("tokens", "input_tokens", "cached_tokens", "output_tokens")],
        "incomplete_meter",
    )
    pending = {"prompt": pilot.prompt(opening), "image": "image" in opening}
    ids = set()
    for step, turn_reply in zip(steps, transcript, strict=True):
        check(
            not env.done and set(step) == {"call_id", "input", "output", "cost"},
            "incomplete_action",
        )
        cid = step["call_id"]
        check(isinstance(cid, str) and cid and cid not in ids, "incomplete_call_id")
        ids.add(cid)
        pilot.same(step["input"], pending, "incomplete_input")
        check(set(step["output"]) == {"tool", "args"}, "incomplete_tool")
        raw = json.dumps(step["output"], ensure_ascii=False, allow_nan=False).encode()
        check(len(raw) + 1 <= 65536, "incomplete_oversize")
        req = pilot.request(raw, opening["tools"])
        pending = env.step(req["tool"], req["args"]) if req is not None else env.step("", {})
        pilot.verify_public(pending)
        pilot.same(turn_reply, {"request": req, "reply": pending}, "incomplete_reply")
    # A terminal physical outcome (submit or cap) must go through check_run instead.
    check(not env.done and pending.get("status") != "sealed", "incomplete_already_done")
    env.done = True
    grade = env.assess()
    pilot.same(r["events"], env.events, "incomplete_events")
    pilot.same(r["grade"], {k: v for k, v in grade.items() if k != "events"}, "incomplete_grade")
    check(
        grade["quality"] == grade["hit"] == 0
        and grade["decision" if row["task"] == "assembly" else "answer"] is None,
        "incomplete_not_failure",
    )
    return {"steps": n, "tokens": r["cost"]["tokens"], "sealed": 0}


def verify_pilot(suite, path, key, row):
    slot = path.stem
    r = pilot.decode(path.read_bytes())
    session = path.parent.parent / "sessions" / slot
    log = [pilot.decode(line) for line in (session / "log.jsonl").read_bytes().splitlines()]
    if slot in PILOT_ORIGINAL:
        from .recover_business import verify_recovered

        check_source(session, PILOT_ORIGINAL[slot])
        witness = pilot.decode((session.parent.parent / "recovery" / (slot + ".json")).read_bytes())
        pilot.same(witness["source_sha256"], PILOT_ORIGINAL[slot], "pilot_source_binding")
        check(witness["result_sha256"] == pilot.compact_digest(r), "pilot_scoring_view")
        data = verify_recovered(r, row, session, witness)
        check(
            r["sealed"] is True
            and data["sealed"] == 1
            and len(r["checks"]) == 2
            and len(r["usage"]) == 1
            and r["checks"][-1]["own_steps"] == 1
            and r["thread"] == log[0]["thread"] == data["thread"]
            and data["tokens"] == r["usage"][0]["total"]
            and data["gates"] == 2
            and data["passed"] == bool(r["grade"]["quality"]),
            "pilot_recovery_identity",
        )
        check_meter(r["usage"], r["checks"][:-1], data["steps"])
        return {
            **data,
            "trace_sha256": d.digest(path),
            "termination": "recovered_after_seal",
            "turn_completed": None,
            "unmetered_followup_requests": 1,
            "usage_receipts": len(r["usage"]),
            "source_sha256": PILOT_ORIGINAL[slot],
        }
    incomplete = log[-1]["kind"] == "incomplete"
    with patch.object(pilot, "MODELS", {"qwen": ENGINE}):
        if incomplete:
            info = verify_incomplete(r, row, log)
            log = log[:-1]  # Marker checked above, then verify ordinary launch and receipts below.
        else:
            info = pilot.check_run(r, "qwen", row)
    pilot.same(
        log[0],
        {"kind": "start", "thread": r["thread"], "pinned": digest(r["instructions"])},
        "pilot_launch",
    )
    check(all(v["kind"] in {"exchange", "turn", "after_close"} for v in log[1:-1]), "pilot_logs")
    pilot.same(
        log[-1], {"kind": "metered", "metrics": r["usage"], "runtime": r["runtime"]}, "pilot_meter"
    )
    for filename, field in [("usage.jsonl", "usage"), ("context-checks.jsonl", "checks")]:
        pilot.same(
            [pilot.decode(line) for line in (session / filename).read_bytes().splitlines()],
            r[field],
            "pilot_receipts",
        )
    check_meter(r["usage"], r["checks"], info["steps"])
    if "image" in r["opening"]:
        check(d.digest(session / "board.jpg") == r["instructions"]["board_digest"], "pilot_board")
    exchanges = [v for v in log if v["kind"] == "exchange"]
    check(len(exchanges) == len(r["steps"]), "pilot_exchanges")
    last = 0
    for i, (s, receipt, ev) in enumerate(
        zip(r["steps"], r["transcript"], exchanges, strict=True), 1
    ):
        end = ev["end"]
        check(
            type(end) in (float, int) and last <= end <= r["cost"]["seconds"] + 0.00001,
            "pilot_step_time",
        )
        pilot.same(
            ev,
            {"kind": "exchange", "id": s["call_id"], "end": end, **s["output"], **receipt},
            "pilot_tool_log",
        )
        expected = end if i < len(exchanges) else r["cost"]["seconds"]
        check(
            set(s["cost"]) == {"seconds"}
            and type(s["cost"]["seconds"]) in (int, float)
            and s["cost"]["seconds"] >= 0
            and abs(s["cost"]["seconds"] - (expected - last)) < 0.000011,
            "pilot_step_duration",
        )
        last = end
    if exchanges:
        check(
            abs(sum(s["cost"]["seconds"] for s in r["steps"]) - r["cost"]["seconds"]) < 0.0001,
            "pilot_duration",
        )
    # Zero-action completions still incur the full request time and tokens above.
    return {
        **info,
        "thread": r["thread"],
        "config_sha256": r["protocol"],
        "trace_sha256": d.digest(path),
        "gates": len(r["checks"]),
        "passed": bool(r["grade"]["quality"]),
        "termination": "model_no_submit"
        if incomplete
        else ("submitted" if r["sealed"] else "action_limit"),
        "seconds": r["cost"]["seconds"],
    }


def one(job):
    suite, path, key, _info = job
    ref = suite + "/" + key + ("" if suite == "pilot" else "/" + path.name)
    try:
        verify = verify_pilot if suite == "pilot" else verify_trace
        return {"ref": ref, "group": suite + "/" + key, "suite": suite, **verify(*job)}
    except ERRORS as exc:
        return {"ref": ref, "error": code(exc)}


def audit(root=OUT, workers=2):
    check(__debug__, "requires_python_assertions")
    pins, plan = goals.protocol(), pilot.load_plan()
    historical, old_counts = previous(pins, plan)
    interrupted = []
    for fam in goals.FAMILIES:
        for old in [base.OUTPUT / fam, base.SOURCES[fam], goals.OUTPUT / fam, pilot.OUT / fam]:
            interrupted.extend(interruptions(old / "infrastructure", historical=True))
    old_interruptions = len(interrupted)
    for suite in EXPECTED:
        interrupted.extend(interruptions(root / suite / "infrastructure"))
    check(
        len(set(interrupted)) == len(interrupted) and not set(interrupted) & historical,
        "interrupted_thread_overlap",
    )
    jobs, pending, errors = [], [], []
    for suite, bank, limit in (("base", base.PIN, 3), ("goals", pins, 1)):
        raw = root / suite / "raw"
        allowed = {raw / k / str(n) / "trace.json" for k in bank for n in range(1, limit + 1)}
        check(not set(raw.glob("*/*/*/trace.json")) - allowed, "unexpected_episode")
        for key, pin in bank.items():
            done = False
            for n in range(1, limit + 1):
                folder = raw / key / str(n)
                path = folder / "trace.json"
                if not path.exists() or read(path)["status"] != "done":
                    check(
                        not any(
                            (raw / key / str(i) / "trace.json").exists()
                            for i in range(n + 1, limit + 1)
                        ),
                        "retry_gap",
                    )
                    break
                jobs.append((suite, folder, key, pin))
                if read(path)["grade"]["correct"] or n == limit:
                    done = True
                    check(
                        not any(
                            (raw / key / str(i) / "trace.json").exists()
                            for i in range(n + 1, limit + 1)
                        ),
                        "retry_after_success",
                    )
                    break
            if not done:
                pending.append(suite + "/" + key)
    runs = root / "pilot/runs"
    check(
        not set(runs.glob("V4-*.json")) - {runs / (k + ".json") for k in plan}, "unexpected_pilot"
    )
    for k, row in plan.items():
        path = runs / (k + ".json")
        if path.is_file():
            jobs.append(("pilot", path, k, row))
        else:
            pending.append("pilot/" + k)
    if workers > 1 and jobs:
        with ProcessPoolExecutor(workers) as pool:
            results = list(pool.map(one, jobs))
    else:
        results = list(map(one, jobs))
    threads = set()
    collisions = 0
    by_group = defaultdict(list)
    verified = []
    for row in results:
        if "error" in row:
            errors.append(row)
            continue
        h = row["thread"]
        if (
            h in threads
            or h in historical
            or h in interrupted
            or not re.fullmatch("[0-9a-f]{64}", h)
        ):
            collisions += 1
            errors.append({"ref": row["ref"], "error": "duplicate_or_invalid_thread"})
            continue
        threads.add(h)
        by_group[row["group"]].append(row)
        verified.append(row)
    counts = {s: Counter(expected=n, verified=0, passed=0, attempts=0) for s, n in EXPECTED.items()}
    for group, rows in by_group.items():
        c = counts[rows[0]["suite"]]
        for row in rows:
            c.update(attempts=1)
            c.update({k: row.get(k, 0) for k in ("tokens", "steps", "sensor_rows", "gates")})
        if group not in pending and not any(
            e["ref"] == group or e["ref"].startswith(group + "/") for e in errors
        ):
            c.update(verified=1, passed=int(rows[-1]["passed"]))
    n = sum(c["verified"] for c in counts.values())
    complete = not errors and not pending and n == sum(EXPECTED.values())
    return {
        "status": "failed" if errors else "complete" if complete else "partial",
        "ok": not errors,
        "complete": complete,
        "expected": sum(EXPECTED.values()),
        "verified": n,
        "recovered_after_seal": sorted(
            r["ref"] for r in verified if r.get("termination") == "recovered_after_seal"
        ),
        "model_unsubmitted": sorted(
            r["ref"].split("/")[1] for r in verified if r.get("termination") == "model_no_submit"
        ),
        "action_limit_unsubmitted": sorted(
            r["ref"].split("/")[1] for r in verified if r.get("termination") == "action_limit"
        ),
        "distinct_threads": len(threads),
        "previous_threads": len(historical),
        "thread_conflicts": collisions,
        "checked_attempts": len(verified),
        "public_protocols": {
            "base": d.digest(base.PINS),
            "goals": d.digest(goals.PINS),
            "pilot": pilot.PILOT_SHA,
        },
        "historical_by_suite": old_counts,
        "prior_interrupted_threads": old_interruptions,
        "new_interrupted_threads": len(interrupted) - old_interruptions,
        "engine": ENGINE,
        "replay": True,
        "totals": counts,
        "pending": pending,
        "errors": errors,
        "scope": "Local Codex and relay receipts, tool I/O, D1-D7 and goals MuJoCo traces, "
        "V4 frozen environment replay and judge. No provider-side state or invoice access.",
        "sessions": verified,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=2)
    parser.add_argument("--root", type=Path, default=OUT)
    parser.add_argument("--require-complete", action="store_true")
    opts = parser.parse_args()
    try:
        report = audit(opts.root, opts.workers)
    except ERRORS as exc:
        report = {
            "status": "failed",
            "ok": False,
            "complete": False,
            "errors": [{"ref": "archive", "error": code(exc)}],
        }
    os.umask(0o077)
    opts.root.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = opts.root / f".audit-{os.getpid()}.tmp"
    temp.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    temp.replace(opts.root / "audit.json")
    print(
        json.dumps({k: v for k, v in report.items() if k not in ("pending", "sessions", "scope")})
    )
    return int(not report["ok"] or opts.require_complete and not report["complete"])


if __name__ == "__main__":
    raise SystemExit(main())
