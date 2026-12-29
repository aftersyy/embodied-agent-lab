"""Read-only paired audit at the Codex application boundary. Never calls a model."""

import csv
import json
import tempfile
from pathlib import Path

from .compare import SOURCES, traces
from .neutral import CASES, LEVELS, PINS, config_hashes, digest
from .run import OUT, d, run, simulator, trial

DEST = OUT.parent / "kimi-context-audit"


def require(condition, kind):
    if not condition:
        raise ValueError(kind)


def inspect(provider, p, t, rig, work, threads, ids, pins):
    level, key, attempt = p.parts[-3:]
    model = "kimi-k3.1-pro" if provider == "kimi" else "gpt-6.3-astra"
    ref = f"{level}/{key}"
    cfg = t["config"]
    base = config_hashes(cfg)
    require(base == pins[ref], "neutral protocol mismatch")
    require(
        set(cfg) == {"board", "board_digest", "base", "developer", "prompt", "tools"},
        "extra config",
    )
    events = [json.loads(z) for z in (p / "wire.jsonl").read_text().splitlines()]
    steps = t["steps"]
    require(
        [z["type"] for z in events]
        == ["thread/start", "turn/start"] + ["call", "reply"] * len(steps) + ["final"],
        "unexpected application event",
    )
    setup, turn = [z["data"] for z in events[:2]]
    expected = {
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
    if provider == "kimi":
        expected["modelProvider"] = "moonshot"
    require(setup == expected, "unexpected initialization fields")
    thread = turn["threadId"]
    require(thread and thread not in threads, "cross-thread reuse")
    threads.add(thread)
    r = t["runtime"]
    require(
        r["isolatedDynamicTools"]
        and r["ephemeral"]
        and r["model"] == model
        and r["effort"] == "high"
        and r["provider"] == ("moonshot" if provider == "kimi" else "openai"),
        "runtime mismatch",
    )
    # Fresh simulator and public instructions are constructed without passing the other run.
    local = trial(work / provider, level, key, int(attempt), rig)
    require(
        not local.history
        and not local.steps
        and not local.prior
        and not local.submission,
        "initial state not empty",
    )
    local.robot("setup", case=local.case)
    board = local.path / "board.jpg"
    require(
        d.digest(board) == d.digest(p / "board.jpg") == base["board"], "rendered board"
    )
    public = [
        {"type": "text", "text": local.prompt, "text_elements": []},
        {"type": "image", "url": d.image_url(board)},
    ]
    require(
        turn
        == {
            "threadId": thread,
            "model": model,
            "effort": "high",
            "summary": "none",
            "input": public,
        },
        "unexpected prompt, extra history or resume",
    )
    images = 0
    counts = [1]
    for i, s in enumerate(steps):
        req, resp = [z["data"] for z in events[2 + 2 * i : 4 + 2 * i]]
        params = req["params"]
        args = params["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        require(
            params["threadId"] == thread
            and req["id"] == resp["id"]
            and params["tool"] == s["tool"]
            and args == s["args"],
            "cross-thread event",
        )
        cid = params["callId"]
        require(cid and cid not in ids and cid == s["id"], "reused tool ID")
        ids.add(cid)
        require(s["before"] == local.left, "budget drift")
        local.steps.append({"cost": 0})
        actual = local.call(s["tool"], **args)
        require(
            s["reply"] == actual and s["cost"] == local.steps[-1]["cost"],
            "feedback differs from independent replay",
        )
        content = [{"type": "inputText", "text": d.compact(actual)}]
        if local.steps[-1].get("jpg"):
            file = local.path / local.steps[-1]["jpg"]
            require(
                d.digest(file) == d.digest(p / s["jpg"]) == s["image_digest"],
                "feedback image differs",
            )
            content.append({"type": "inputImage", "imageUrl": d.image_url(file)})
            images += 1
        require(
            resp["result"]
            == {
                "success": actual["status"] not in ("invalid", "closed", "over_budget"),
                "contentItems": content,
            },
            "extra or altered response",
        )
        counts.append(images + 1)
    require(events[-1]["data"] == {"text": t["message"]}, "final summary mismatch")
    if provider == "kimi":
        require(
            [x["images"] for x in r["requests"]] == counts,
            "expected image count does not follow this trial",
        )
    return {
        "model": model,
        "level": level,
        "case": key,
        "attempt": int(attempt),
        "thread_digest": digest(thread),
        "input_digest": digest(public),
        "steps": len(steps),
        "images": images,
        "protocol": base,
        "trace_sha256": d.digest(p / "trace.json"),
        "wire_sha256": d.digest(p / "wire.jsonl"),
        "status": "pass",
    }


def audit():
    pins = run.read(PINS)
    threads = set()
    ids = set()
    rows = []
    with (
        tempfile.TemporaryDirectory(prefix="context-verification-") as folder,
        simulator() as rig,
    ):
        for key in CASES:
            for level in LEVELS:
                pair = []
                for family, path in SOURCES.items():
                    entries = list(traces(path, level, key))
                    require(bool(entries), "missing attempt")
                    for p, t in entries:
                        rec = inspect(
                            family, p, t, rig, Path(folder), threads, ids, pins
                        )
                        rows.append(rec)
                        pair.append(rec["input_digest"])
                require(len(set(pair)) == 1, "unmatched pair")
                print("pass", key, level, len(pair), flush=True)
    totals = {
        "pairs": len(CASES) * len(LEVELS),
        "attempts": len(rows),
        "unique_threads": len(threads),
        "unique_calls": len(ids),
        "images": sum(x["images"] for x in rows),
    }
    require(
        totals
        == {
            "pairs": 9,
            "attempts": 20,
            "unique_threads": 20,
            "unique_calls": 83,
            "images": 56,
        },
        "historical scope changed",
    )
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST / "audit.json").write_text(
        json.dumps(
            {
                "scope": "Recorded Codex application calls only. No archived complete provider HTTP payloads.",
                "totals": totals,
                "attempts": rows,
            },
            indent=2,
        )
    )
    with (DEST / "attempts.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "模型",
                "层级",
                "题目",
                "尝试",
                "会话摘要",
                "共同初始输入摘要",
                "本局回执数",
                "本局回传图片数",
                "核验",
            ]
        )
        for x in rows:
            w.writerow(
                [
                    x["model"],
                    x["level"],
                    x["case"],
                    x["attempt"],
                    x["thread_digest"],
                    x["input_digest"],
                    x["steps"],
                    x["images"],
                    "通过",
                ]
            )
    print(totals)


if __name__ == "__main__":
    audit()
