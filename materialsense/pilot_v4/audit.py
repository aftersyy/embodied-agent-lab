"""Offline verification of the frozen 156 x 3 pilot, including incomplete snapshots.

Only the frozen evaluator/inputs and exact runs/V4-XXXX.json files are read.
Stored incremental inputs can be verified. Provider-side state cannot be inferred.
"""

import argparse
import base64
import csv
import hashlib
import io
import json
import math
import os
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from materials_v4.assembly import Assembly
from materials_v4.host import request, verify_public
from materials_v4.match import Match

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/benchmark/v4-trio"
PLAN = ROOT / "output/benchmark/v4/plan"
PILOT_SHA = "66c6d125fb8ae17f78dc7c569ff51dbb5b16c6f179bc598127b57f63f64c7cec"
HASHES_SHA = "4be130756c404c71c58eda2b37821116d7c9e79d57f7f9bd4c5bf2d48b2917f6"
FAMILIES = ("astra", "kimi", "deepseek")
MODELS = {
    "astra": ("gpt-6.3-astra", "high", "openai"),
    "kimi": ("kimi-k3.1-pro", "high", "moonshot"),
    "deepseek": ("deepseek-flash", "max", "deepseek"),
}
PINNED = (
    "materials_v4/host.py",
    "materials_v4/fixture.py",
    "materials_v4/assembly.py",
    "materials_v4/match.py",
    "output/benchmark/v4/assembly/board.jpg",
    "output/benchmark/v4/assembly/observations.json",
    "output/benchmark/v4/leather/records.json",
)


class Rejected(ValueError):
    """Only constant, non-identifying codes may enter the public audit."""


def ensure(ok, code):
    if not ok:
        raise Rejected(code)


def unique(fields):
    out = dict(fields)
    ensure(len(out) == len(fields), "duplicate_field")
    return out


def decode(raw):
    obj = json.loads(raw, object_pairs_hook=unique)
    json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
    ensure(isinstance(obj, dict), "object_required")
    return obj


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False)


def same(a, b, code):
    # Ordinary Python equality would silently equate booleans and integer grades.
    ensure(canonical(a) == canonical(b), code)


def load_plan():
    raw = (PLAN / "pilot.csv").read_bytes()
    frozen = (PLAN / "hashes.json").read_bytes()
    ensure(
        digest(raw) == PILOT_SHA and digest(frozen) == HASHES_SHA, "manifest_changed"
    )
    hashes = decode(frozen)
    for k in PINNED:
        ensure(digest((ROOT / k).read_bytes()) == hashes[k], "judge_or_data_changed")
    plan = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        slot = row["slot"]
        ensure(
            slot not in plan and row["pilot"] == "1" and not row["fault"], "bad_plan"
        )
        env = environment(row)
        ensure(
            digest(canonical(env.opening()).encode()) == row["protocol"],
            "opening_drift",
        )
        plan[slot] = row
    ensure(len(plan) == 156, "bad_plan_size")
    return plan


def environment(row):
    return {"match": Match, "assembly": Assembly}[row["task"]](row["key"], row["mode"])


def prompt(opening):
    return json.dumps(
        {k: v for k, v in opening.items() if k not in ("tools", "image")},
        ensure_ascii=False,
        allow_nan=False,
    )


def instructions(opening):
    # Independent snapshot of pilot_v4.protocol. No workers or providers are imported.
    suffix = {
        "probe": "intent: min length=1, max length=160.",
        "submit": ("pred_mm: >=0, <=3; set_N: >=0, <=3; " if "order" in opening else "")
        + "confidence: >=0, <=1.",
    }
    tools = [
        {
            "type": "function",
            "name": name,
            "description": item["description"]
            + " Parameter constraints: "
            + suffix[name],
            "inputSchema": item["input_schema"],
            "deferLoading": False,
        }
        for name, item in sorted(opening["tools"].items())
    ]
    board = opening.get("image")
    return {
        "base": "你是材料检测工位的机器人操作员。仅根据本次工单、提供的观测和本局工具回执完成任务，独立作答。",
        "developer": "按题面和工具约定操作。每次只调用一个工具，收到回执后再决定下一步。需要 intent 时用一句话概括检测目的。最后必须调用 submit 提交，收到 sealed 后停止操作，仅回复「已提交」。",
        "prompt": prompt(opening),
        "tools": tools,
        "board_digest": digest(base64.b64decode(board.split(",", 1)[1], validate=True))
        if board
        else None,
    }


def cost_check(cost):
    ensure(isinstance(cost, dict), "cost")
    for k in ("tokens", "input_tokens", "output_tokens", "cached_tokens"):
        ensure(type(cost.get(k)) is int and cost[k] >= 0, "token_count")
    ensure(
        cost["tokens"] == cost["input_tokens"] + cost["output_tokens"]
        and cost["cached_tokens"] <= cost["input_tokens"],
        "token_sum",
    )
    t = cost.get("seconds")
    ensure(type(t) in (int, float) and math.isfinite(t) and t >= 0, "duration")


def compact_digest(x):
    return digest(
        json.dumps(
            x,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )


def wire_schema(x):
    if isinstance(x, dict):
        return {
            k: wire_schema(v)
            for k, v in x.items()
            if k not in {"minimum", "maximum", "minLength", "maxLength", "maxItems"}
        }
    if isinstance(x, list):
        return [wire_schema(v) for v in x]
    return x


def stamp_fields(info):
    # The provider schema and the local validator have separate signatures.
    tools = [
        {
            "type": "function",
            "name": t["name"],
            "description": t["description"],
            "strict": False,
            "parameters": wire_schema(t["inputSchema"]),
        }
        for t in info["tools"]
    ]
    for tool in tools:
        for spec in tool["parameters"]["properties"].values():
            if "enum" in spec and all(isinstance(v, str) for v in spec["enum"]):
                spec.setdefault("type", "string")
    pins = {
        k: compact_digest(info[k]) for k in ("base", "developer", "prompt", "tools")
    }
    pins["board"] = info["board_digest"]
    return {"protocol": pins, "tool_schema_sha256": compact_digest(tools)}


def verify_runtime(r):
    family = r["family"]
    model, effort, provider = MODELS[family]
    runtime = r["runtime"]
    required = {
        "model": model,
        "effort": effort,
        "provider": provider,
        "thread_sha256": r["thread"],
        "ephemeral": True,
        "networkAccess": False,
        "isolatedDynamicTools": True,
        "instructionSources": [],
    }
    same({k: runtime.get(k) for k in required}, required, "runtime")
    ensure(
        set(runtime) <= set(required) | {"codex", "mujoco", "rua", "tokens"},
        "runtime_fields",
    )
    usage, stamps = r["usage"], r["checks"]
    ensure(isinstance(usage, list) and usage and isinstance(stamps, list), "usage")
    ensure(
        (len(usage) == 1 and not stamps)
        if family == "astra"
        else len(stamps) == len(usage),
        "stamp_count",
    )
    counters = {
        "input_tokens": "input",
        "output_tokens": "output",
        "cached_tokens": "cached",
        "tokens": "total",
    }
    allowed = {model}
    if family == "deepseek":
        allowed.add("deepseek-v4.1-flash-1214")
    common = stamp_fields(r["instructions"])
    last = 0
    for i, item in enumerate(usage, 1):
        ensure(item["model"] in allowed and item["effort"] == effort, "usage_model")
        ensure(
            all(type(item[f]) is int and item[f] >= 0 for f in counters.values()),
            "usage_fields",
        )
        if not stamps:
            continue
        ensure(item["images"] == int("image" in r["opening"]), "image_count")
        stamp = stamps[i - 1]
        expected = {
            **common,
            "accepted": True,
            "request": i,
            "model": model,
            "effort": effort,
            "thread_sha256": r["thread"],
        }
        same({k: stamp.get(k) for k in expected}, expected, "gate_stamp")
        ensure(
            set(stamp) == set(expected) | {"input_sha256", "body_sha256", "own_steps"},
            "gate_fields",
        )
        for k in ("body_sha256", "input_sha256"):
            ensure(
                isinstance(stamp[k], str) and re.fullmatch("[0-9a-f]{64}", stamp[k]),
                "gate_digest",
            )
        n = stamp["own_steps"]
        ensure(
            type(n) is int and last <= n <= len(r["steps"]) and (i > 1 or n == 0),
            "foreign_history",
        )
        last = n
    for key, field in counters.items():
        ensure(sum(v[field] for v in usage) == r["cost"][key], "usage_sum")


def check_run(r, family, row):
    ensure(
        set(r)
        <= {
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
        "run_fields",
    )
    ensure(r["family"] == family and r["slot"] == row["slot"], "wrong_slot")
    expected = {k: row[k] for k in ("task", "key", "mode")}
    same(r["config"], dict(expected, fault=None), "wrong_config")
    ensure(r["protocol"] == row["protocol"], "protocol")
    env = environment(row)
    public = env.opening()
    verify_public(public)
    same(r["opening"], public, "opening")
    same(r["instructions"], instructions(public), "instructions")
    cost_check(r["cost"])
    transcript = r["transcript"]
    steps = r["steps"]
    ensure(
        isinstance(transcript, list)
        and isinstance(steps, list)
        and len(steps) == len(transcript)
        and 0 < len(steps) <= 8,
        "step_count",
    )
    pending = {"prompt": prompt(public), "image": "image" in public}
    call_ids = set()
    for i, (step, turn) in enumerate(zip(steps, transcript, strict=True), 1):
        ensure(not env.done, "post_close")
        ensure(set(step) == {"call_id", "input", "output", "cost"}, "step_fields")
        cid = step["call_id"]
        ensure(isinstance(cid, str) and cid and cid not in call_ids, "call_id")
        call_ids.add(cid)
        same(step["input"], pending, f"input.{i}")
        ensure(set(step["output"]) == {"tool", "args"}, "action_fields")
        raw = json.dumps(step["output"], ensure_ascii=False, allow_nan=False).encode()
        ensure(len(raw) + 1 <= 65536, "oversize")
        req = request(raw, public["tools"])
        same(turn["request"], req, f"request.{i}")
        pending = (
            env.step(req["tool"], req["args"]) if req is not None else env.step("", {})
        )
        verify_public(pending)
        same(turn, {"request": req, "reply": pending}, f"reply.{i}")
    ensure(env.done, "truncated")
    same(r["sealed"], pending["status"] == "sealed", "sealed")
    grade = env.assess()
    same(r["events"], env.events, "events")
    same(r["grade"], {k: v for k, v in grade.items() if k != "events"}, "grade")
    verify_runtime(r)
    return {
        "steps": len(steps),
        "tokens": r["cost"]["tokens"],
        "sealed": int(r["sealed"]),
    }


def files():
    for family in FAMILIES:
        folder = OUT / family / "runs"
        if not folder.exists():
            continue
        ensure(
            not folder.is_symlink() and not folder.parent.is_symlink(), "linked_folder"
        )
        for path in sorted(folder.glob("V4-*.json")):
            if not re.fullmatch(r"V4-[0-9]{4}\.json", path.name):
                continue
            yield family, path.stem, path


def audit(plan, entries):
    by_thread = defaultdict(list)
    checks = {}
    issues = defaultdict(list)
    found = set()
    unknown = []
    for family, slot, source in entries:
        key = family, slot
        if family not in FAMILIES or slot not in plan:
            unknown.append(key)
            continue
        if key in found:
            issues[key].append("duplicate_file")
            continue
        found.add(key)
        try:
            if isinstance(source, Path):
                ensure(not source.is_symlink() and source.is_file(), "not_regular")
                source = source.read_bytes()
            r = decode(source)
            thread = r.get("thread")
            ensure(
                isinstance(thread, str) and re.fullmatch("[0-9a-f]{64}", thread),
                "thread",
            )
            by_thread[thread].append(key)
            checks[key] = check_run(r, family, plan[slot])
        except Rejected as exc:
            issues[key].append(str(exc))
        except (
            OSError,
            KeyError,
            IndexError,
            ValueError,
            TypeError,
            RuntimeError,
            OverflowError,
            RecursionError,
            AssertionError,
        ) as exc:
            issues[key].append("unreadable." + type(exc).__name__)
    shared = []
    for group in by_thread.values():
        if len(group) > 1:
            shared.append(group)
            for key in group:
                issues[key].append("thread_reused")
    valid = set(checks) - set(issues)
    families = {}
    planned = Counter(r["task"] + "." + r["mode"] for r in plan.values())
    for f in FAMILIES:
        missing = sorted(k for k in plan if (f, k) not in found)
        failures = {k: v for (fam, k), v in sorted(issues.items()) if fam == f}
        good = sorted(k for fam, k in valid if fam == f)
        counts = Counter(plan[s]["task"] + "." + plan[s]["mode"] for s in good)
        families[f] = {
            "expected": len(plan),
            "found": len(plan) - len(missing),
            "verified": len(good),
            "missing": missing,
            "failed": failures,
            "by_mode": {
                k: {"verified": counts[k], "expected": n}
                for k, n in sorted(planned.items())
            },
            **{
                k: sum(checks[f, s][k] for s in good)
                for k in ("steps", "tokens", "sealed")
            },
        }
    expected = len(FAMILIES) * len(plan)
    ok = not issues and not unknown
    complete = ok and len(valid) == expected
    return {
        "status": "failed" if not ok else "complete" if complete else "in_progress",
        "ok": ok,
        "complete": complete,
        "pilot_sha256": PILOT_SHA,
        "expected": expected,
        "found": len(found),
        "verified": len(valid),
        "missing": expected - len(found),
        "invalid": len(issues),
        "unexpected": unknown,
        "unique_threads": len(by_thread),
        "shared_threads": shared,
        "paired_verified": sum(all((f, s) in valid for f in FAMILIES) for s in plan),
        "families": families,
        "scope": "逐局验证冻结题面、增量输入、线程摘要、工具回执、事件和评分。Kimi 与 DeepSeek 另核对请求审计标记及工具摘要。Astra 使用本地会话记录。未留存服务端完整请求，无法证明服务端缓存、内部状态或实际计费。",
    }


def write_report(report):
    OUT.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=OUT, delete=False
    ) as fp:
        json.dump(report, fp, ensure_ascii=False, allow_nan=False, indent=2)
        fp.write("\n")
    os.replace(fp.name, OUT / "audit.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-complete", action="store_true")
    opts = parser.parse_args()
    try:
        result = audit(load_plan(), files())
    except (OSError, Rejected) as e:
        result = {
            "ok": False,
            "complete": False,
            "status": "blocked",
            "error": str(e) if isinstance(e, Rejected) else type(e).__name__,
        }
    write_report(result)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k not in ("families", "shared_threads", "scope", "unexpected")
            }
        )
    )
    return int(not result["ok"] or (opts.require_complete and not result["complete"]))


if __name__ == "__main__":
    raise SystemExit(main())
