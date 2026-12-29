"""Offline D5 goal-only audit. Run from tactile_lab with python -B -m d5_goals.audit_run.

The default evaluates every completed trace and reports the unfilled slots separately.
--replay also recomputes the physical responses from the recorded commands in MuJoCo.
--require-complete exits unsuccessfully unless all 162 distinct sessions were verified.
This module never contacts a provider. Only counts, fixed codes and hashes are exported.
"""

import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from kimi_trial.isolation import tools_for
from kimi_trial.neutral import config_hashes, digest
from materials_v2.judge import assess
from materials_v2.run import d, read
from trio.plan import MODELS, ROOT

from . import LEVELS, bank, calibrate_reading, diagnose, prompt

OUTPUT = ROOT / "output/benchmark/d5-goals"
PINS = Path(__file__).with_name("protocol.json")
CASES = bank()
FAMILIES = ("astra", "kimi", "deepseek")
TASKS = {f"{l}/{k}": c for l in LEVELS for k, c in CASES.items()}
HINTS = (
    "先选",
    "底垫须",
    "扫纹仅算",
    "垂直于印线",
    "K=",
    "软硬需要",
    "先按压",
    "先称重",
    "先扫纹",
    "先测底垫",
    "先测质量",
    "先测间距",
    "1.55",
    "reference_depth_mm",
    "source_id",
    "expected",
    "pivot",
    "first_method_ok",
    "second_method_ok",
)
CALIBRATION = {"reference_depth_mm", "tolerance_mm", "instrument_status"}


class Invalid(Exception):
    """Only fixed error codes below are safe for output."""


# Fail closed on malformed records without printing raw task, response or credential text.
BAD_RECORD = (
    Invalid,
    OSError,
    ValueError,
    TypeError,
    LookupError,
    AttributeError,
    ArithmeticError,
    AssertionError,
    RuntimeError,
    csv.Error,
)


def check(condition, code):
    if not condition:
        raise Invalid(code)


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def protocol():
    pins = read(PINS)
    check(set(pins) == set(TASKS), "protocol_slots")
    check(len({r["board"] for r in pins.values()}) == 1, "board_not_blind")
    for level in LEVELS:
        groups = defaultdict(set)
        schemas = set()
        for key, case in CASES.items():
            text = prompt(case, level)
            pin = pins[f"{level}/{key}"]
            check(
                pin["prompt"] == digest(text)
                and pin["base"] == digest(d.BASE)
                and pin["developer"] == digest(d.GUIDE),
                "prompt_source",
            )
            check(not any(h in text for h in HINTS), "strategy_hint")
            schemas.add(pin["tools"])
            groups[digest(pin)].add(case["expected"])
        check(len(schemas) == 1, "goal_dependent_tools")
        check(
            sorted(map(len, groups.values())) == [2, 2, 2, 4, 4, 4], "answer_dependent_public_input"
        )
    return pins


def usage(folder, fam, tr, thread, pin):
    rt = tr["runtime"]
    u = rt["tokens"]
    check(all(type(v) is int and v >= 0 for v in u.values()), "token_type")
    check(
        u["totalTokens"] == u["inputTokens"] + u["outputTokens"] > 0
        and u["cachedInputTokens"] <= u["inputTokens"],
        "tokens",
    )
    if fam == "astra":
        return 0  # Only app-server usage is retained for GPT.
    model, effort, _ = MODELS[fam]
    requests = lines(folder / "usage.jsonl")
    gates = lines(folder / "context-checks.jsonl")
    check(requests == rt["requests"] and len(gates) == len(requests) > 0, "relay_request_count")
    check(rt["thread_sha256"] == thread, "relay_thread")
    check(
        [g["own_steps"] for g in gates] == list(range(len(tr["steps"]) + 1))
        or (len(tr["steps"]) == 20 and [g["own_steps"] for g in gates] == list(range(20))),
        "relay_step_order",
    )
    tools_hash = digest(tools_for(SimpleNamespace(config=tr["config"])))
    for i, (g, r) in enumerate(zip(gates, requests, strict=True)):
        check(
            g["request"] == i + 1
            and g["accepted"] is True
            and g["protocol"] == pin
            and g["thread_sha256"] == thread
            and g["tool_schema_sha256"] == tools_hash
            and g["model"] == model
            and g["effort"] == r["effort"] == effort,
            "relay_gate",
        )
        check(
            all(re.fullmatch("[0-9a-f]{64}", g[k]) for k in ("input_sha256", "body_sha256")),
            "relay_digest",
        )
        check(
            r["model"] == model or (fam == "deepseek" and r["model"] == "deepseek-v4.1-flash-1214"),
            "relay_model",
        )
        check(
            0 <= r["cached"] <= r["input"]
            and r["output"] >= 0
            and r["input"] + r["output"] == r["total"] > 0,
            "relay_usage",
        )
        check(r["images"] == 1 + sum("jpg" in s for s in tr["steps"][:i]), "relay_images")
    for src, dst in (
        ("total", "totalTokens"),
        ("input", "inputTokens"),
        ("output", "outputTokens"),
        ("cached", "cachedInputTokens"),
    ):
        check(sum(r[src] for r in requests) == u[dst], "relay_totals")
    return len(gates)


def make_arm(c):
    import mujoco as mj

    from materials_v2.motion import Arm

    arm = Arm(c)
    # Same zeroed display state before the initial picture as View.opening.
    pos = arm.d.qpos.copy()
    arm.d.qpos[0] = 1.3
    arm.d.qpos[31:] = 0
    mj.mj_forward(arm.m, arm.d)
    arm.d.qpos[:] = pos
    mj.mj_forward(arm.m, arm.d)
    return arm


def motion(arm, folder, level, step, left, i):
    from materials_v2.motion import act, nums

    args = {k: v for k, v in step["args"].items() if k not in ("basis", "intent")}
    rows = []
    points = []

    def emit(row):
        vals = {
            **row,
            **dict(zip(("cmd_x", "cmd_y", "cmd_z", "yaw", "hand"), arm.pose)),
            **{f"q{j}": x for j, x in enumerate(arm.d.qpos[:31])},
        }
        if not rows:
            rows.append(list(vals))
        if (len(rows) - 1) % 4 == 0:
            points.append(nums([row["t"], row["F"], row["F2"], row["sink"]]))
        rows.append([v if isinstance(v, str) else str(round(float(v), 7)) for v in vals.values()])

    arm.emit = emit
    obs = calibrate_reading(act(arm, level, args))
    check(dict(obs, remaining=left) == step["reply"], "physics_reply")
    check(bool(rows) == ("jpg" in step), "physics_media")
    if rows:
        with (folder / f"{i:02}.csv").open() as f:
            check(list(csv.reader(f)) == rows and points == step["series"], "sensor_trace")
    return max(0, len(rows) - 1)


def steps(folder, c, level, tr, wire, thread_id, replay):
    arm = make_arm(c) if replay else None
    schemas = {s["name"]: Draft202012Validator(s["inputSchema"]) for s in tr["config"]["tools"]}
    left, sealed, history, ids, turns = c["budget"], False, [], set(), set()
    sensor_rows = 0
    for i, s in enumerate(tr["steps"], 1):
        call, reply = wire[2 * i], wire[2 * i + 1]
        req = call["data"]["params"]
        args = req["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        tool = s["tool"]
        check(
            call["data"]["method"] == "item/tool/call"
            and not req.get("namespace")
            and req["threadId"] == thread_id
            and req["callId"] == s["id"]
            and s["id"]
            and s["id"] not in ids
            and req["tool"] == tool
            and tool in schemas
            and args == s["args"],
            "foreign_or_modified_call",
        )
        turns.add(req["turnId"])
        ids.add(s["id"])
        check(
            s["before"] == left and call["t"] <= s["t"] <= reply["t"] <= s["end"] <= tr["duration"],
            "budget_or_time",
        )
        obs = s["reply"]
        cost = 0
        executed = False
        if not schemas[tool].is_valid(args):
            check(obs == {"status": "invalid", "remaining": left}, "schema_rejection")
        elif sealed:
            check(obs == {"status": "closed"}, "after_submission")
        elif tool == "observe":
            check(
                obs == {"status": "history", "remaining": left, "measurements": history},
                "foreign_history",
            )
        elif tool == "submit":
            check(
                obs == {"status": "sealed", "remaining": left, "answer": args["answer"]}, "submission"
            )
            sealed = True
        elif not left and args.get("read") != "state":
            check(obs == {"status": "over_budget", "remaining": left}, "over_budget")
        else:
            executed = True
            cost = int(args.get("read") != "state")
            left -= cost
            check(
                obs["remaining"] == left
                and obs["status"] in ("measured", "miss", "invalid", "state", "safety_stop"),
                "robot_reply",
            )
            base = {k: v for k, v in obs.items() if k not in CALIBRATION}
            check(
                calibrate_reading(base) == obs
                and not set(obs).intersection(
                    {"expected", "grade", "book", "pivot", "task", "compatible", "source_id"}
                ),
                "private_or_unjustified_feedback",
            )
            history.append({k: v for k, v in obs.items() if k not in ("state", "relative_um")})
            if replay:
                sensor_rows += motion(arm, folder, level, s, left, i)
        check(cost == s["cost"] and left >= 0, "charge")
        visible = [{"type": "inputText", "text": d.compact(obs)}]
        if "jpg" in s:
            check(
                executed
                and s["jpg"] == f"{i:02}.jpg"
                and s["csv"] == f"{i:02}.csv"
                and s["image_digest"] == d.digest(folder / s["jpg"]),
                "image",
            )
            visible.append({"type": "inputImage", "imageUrl": d.image_url(folder / s["jpg"])})
        ok = obs["status"] not in ("invalid", "over_budget", "closed")
        check(
            reply["data"]
            == {"id": call["data"]["id"], "result": {"success": ok, "contentItems": visible}},
            "wire_reply",
        )
    recorded = [e for e in tr["events"] if e["event"] == "turn"]
    if recorded:
        check(
            len(recorded) == 1
            and recorded[0]["status"] == "completed"
            and turns <= {recorded[0]["turn_id"]},
            "cross_turn",
        )
    else:
        check(
            len(turns) <= 1
            and len(tr["steps"]) == 20
            and any(e["event"] == "call_limit" for e in tr["events"]),
            "missing_turn",
        )
    return sensor_rows


def verify(job):
    fam, key, folder, pin, replay = job
    level, case_id = key.split("/")
    case = CASES[case_id]
    tr = read(folder / "trace.json")
    rt, cfg = tr["runtime"], tr["config"]
    model, effort, provider = MODELS[fam]
    check(
        tr["status"] == "done"
        and rt["level"] == level
        and rt["case"] == case_id
        and tr["id"] == "1"
        and all(tr[k] == case[k] for k in ("budget", "task", "family", "block")),
        "case_identity",
    )
    check(
        (rt["model"], rt["effort"], rt["provider"]) == (model, effort, provider)
        and rt["isolatedDynamicTools"] is True
        and rt["ephemeral"] is True,
        "identity",
    )
    check(
        config_hashes(cfg) == pin
        and cfg["board"] == "board.jpg"
        and d.digest(folder / "board.jpg") == pin["board"]
        and cfg["prompt"] == prompt(case, level),
        "public_digest",
    )
    check(not any(h in d.compact(cfg["tools"]) for h in HINTS), "tool_hint")
    wire = lines(folder / "wire.jsonl")
    n = len(tr["steps"])
    check(
        0 <= n == rt["calls"] <= 20
        and tr["duration"] > 0
        and [r["type"] for r in wire]
        == ["thread/start", "turn/start"] + ["call", "reply"] * n + ["final"]
        and wire[-1]["data"] == {"text": tr["message"]},
        "wire_shape",
    )
    times = [w["t"] for w in wire]
    check(times == sorted(times) and 0 <= times[0] <= times[-1] <= tr["duration"], "wire_time")
    setup = {
        "model": model,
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
    }
    if fam != "astra":
        setup["modelProvider"] = provider
    check(wire[0]["data"] == setup, "thread_setup")
    turn = wire[1]["data"]
    tid = turn["threadId"]
    check(
        isinstance(tid, str)
        and tid
        and turn
        == {
            "threadId": tid,
            "model": model,
            "effort": effort,
            "summary": "none",
            "input": [
                {"type": "text", "text": prompt(case, level), "text_elements": []},
                {"type": "image", "url": d.image_url(folder / "board.jpg")},
            ],
        },
        "foreign_input",
    )
    # Normalize across provider branches for the global distinct-thread test.
    thread = hashlib.sha256(tid.encode()).hexdigest()
    stored = thread if fam == "astra" else digest(tid)
    check(rt["thread_sha256"] == stored, "runtime_thread")
    gates = usage(folder, fam, tr, stored, pin)
    sensors = steps(folder, case, level, tr, wire, tid, replay)
    grade = assess(case, tr["steps"])
    check(grade == tr["grade"] and diagnose(case, tr["steps"])["passed"] == grade["correct"], "judge")
    (result,) = (folder / "uni").glob("*/result.json")
    sdk = read(result)
    check(sdk["accepted"] and sdk["task_success"] == grade["correct"], "sdk")
    return {
        "ref": fam + "/" + key,
        "thread_sha256": thread,
        "config_sha256": digest(pin),
        "runtime_thread_sha256": stored,
        "steps": n,
        "gates": gates,
        "calibrated": sum("reference_depth_mm" in s["reply"] for s in tr["steps"]),
        "outside_calibration": sum("instrument_status" in s["reply"] for s in tr["steps"]),
        "tokens": rt["tokens"]["totalTokens"],
        "sensor_rows": sensors,
        "passed": grade["correct"],
        "trace_sha256": d.digest(folder / "trace.json"),
        "wire_sha256": d.digest(folder / "wire.jsonl"),
    }


def audit_job(job):
    try:
        return verify(job)
    except BAD_RECORD as exc:
        code = str(exc) if isinstance(exc, Invalid) else type(exc).__name__
        return {"ref": job[0] + "/" + job[1], "error": code}


def audit(root=OUTPUT, replay=False, workers=1):
    pins = protocol()
    jobs, pending, errors = [], [], []
    interrupted = Counter()
    previous = set()
    for fam in FAMILIES:
        for archive in (root / fam / "infrastructure").glob("*/*/*/trace.json"):
            interrupted[fam] += 1
            try:
                old = read(archive)
                check(
                    old["status"] != "done"
                    and not any(s.get("reply", {}).get("status") == "sealed" for s in old["steps"]),
                    "discarded_submission",
                )
                wire = archive.parent / "wire.jsonl"
                if wire.exists():
                    for ev in lines(wire):
                        if ev["type"] == "turn/start":
                            h = hashlib.sha256(ev["data"]["threadId"].encode()).hexdigest()
                            check(h not in previous, "reused_interrupted_thread")
                            previous.add(h)
            except BAD_RECORD as exc:
                code = str(exc) if isinstance(exc, Invalid) else "interrupted_unreadable"
                errors.append({"ref": fam, "error": code})
        raw = root / fam / "raw"
        allowed = {raw / key / "1" / "trace.json" for key in TASKS}
        if any(f not in allowed for f in raw.glob("*/*/*/trace.json")):
            errors.append({"ref": fam, "error": "unexpected_slot_or_retry"})
        for key, pin in pins.items():
            folder = raw / key / "1"
            path = folder / "trace.json"
            try:
                if path.exists() and read(path)["status"] == "done":
                    jobs.append((fam, key, folder, pin, replay))
                else:
                    pending.append(fam + "/" + key)
            except BAD_RECORD:
                errors.append({"ref": fam + "/" + key, "error": "trace_unreadable"})
    if workers > 1 and jobs:
        with ProcessPoolExecutor(workers) as pool:
            rows = list(pool.map(audit_job, jobs))
    else:
        rows = list(map(audit_job, jobs))
    threads, totals, verified = set(), {fam: Counter() for fam in FAMILIES}, []
    for row in rows:
        if "error" in row:
            errors.append(row)
            continue
        thread = row["thread_sha256"]
        if thread in threads or thread in previous:
            errors.append({"ref": row["ref"], "error": "duplicate_thread"})
            continue
        threads.add(thread)
        verified.append(row)
        counts = totals[row["ref"].split("/")[0]]
        counts.update(sessions=1, passed=int(row["passed"]))
        counts.update(
            {
                k: row[k]
                for k in (
                    "steps",
                    "gates",
                    "tokens",
                    "sensor_rows",
                    "calibrated",
                    "outside_calibration",
                )
            }
        )
    complete = len(verified) == len(FAMILIES) * len(TASKS) and not errors
    return {
        "status": "failed" if errors else "complete" if complete else "partial",
        "complete": complete,
        "expected": len(FAMILIES) * len(TASKS),
        "completed": len(jobs),
        "verified": len(verified),
        "distinct_threads": len(threads),
        "protocol_sha256": d.digest(PINS),
        "protocol_slots": len(pins),
        "initial_boards": 1,
        "public_hashes": pins,
        "interrupted": interrupted,
        "prompt_checks": {
            "identical_board": True,
            "same_tools_within_level": True,
            "same_prompt_across_hidden_answers": True,
            "strategy_hint_matches": 0,
            "distinct_candidate_sets": 6,
        },
        "checks": "Codex application I/O for all. Kimi and DeepSeek also have pre-send "
        "gate and usage receipts. Provider-internal state is not visible.",
        "replay": replay,
        "totals": totals,
        "errors": errors,
        "pending": pending,
        "sessions": verified,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=OUTPUT)
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=1)
    args = parser.parse_args()
    try:
        result = audit(args.root, args.replay, args.workers)
    except BAD_RECORD as exc:
        code = str(exc) if isinstance(exc, Invalid) else type(exc).__name__
        result = {
            "status": "failed",
            "complete": False,
            "errors": [{"ref": "protocol", "error": code}],
        }
    os.umask(0o077)
    args.root.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = args.root / f".audit-{os.getpid()}.tmp"
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(args.root / "audit.json")
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k in ("status", "expected", "verified", "distinct_threads", "totals", "replay")
            }
        )
    )
    if result["errors"] or args.require_complete and not result["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
