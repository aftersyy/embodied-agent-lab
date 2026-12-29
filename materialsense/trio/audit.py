"""Offline context, token, source, video and physics verification. No model requests."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from kimi_trial.compare import traces, write_table
from kimi_trial.neutral import config_hashes, digest
from materials_v2 import audit, run
from materials_v2.run import d

from .plan import MODELS, NAMES, OUTPUT, PINS, TASKS, plan

BANK = run.make()
PIN = run.read(PINS)
SOURCES = {
    "astra": run.DEFAULT,
    "kimi": OUTPUT / "kimi/raw",
    "deepseek": OUTPUT / "deepseek/raw",
}
ORDER = tuple(SOURCES)


def lines(p):
    return [json.loads(s) for s in p.read_text().splitlines()]


def paths(family):
    for level, case in TASKS:
        for p, tr in traces(SOURCES[family], level, case):
            yield p


def one(job):
    family, path = job
    t = run.read(path / "trace.json")
    rt = t["runtime"]
    model, effort, provider = MODELS[family]
    level, case, k = path.parts[-3:]
    key = level + "/" + case
    ref = key + "/" + k
    pins = PIN[key]
    assert pins == config_hashes(t["config"])
    events = lines(path / "wire.jsonl")
    start, turn = [z["data"] for z in events[:2]]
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
        "dynamicTools": t["config"]["tools"],
    }
    if family != "astra":
        expected["modelProvider"] = provider
    assert start == expected
    assert turn == {
        "threadId": turn["threadId"],
        "model": model,
        "effort": effort,
        "summary": "none",
        "input": [
            {
                "type": "text",
                "text": run.prompt(BANK[case], level),
                "text_elements": [],
            },
            {"type": "image", "url": d.image_url(path / "board.jpg")},
        ],
    }
    thread = digest(turn["threadId"])
    assert len({s["id"] for s in t["steps"]}) == len(t["steps"])
    counts = Counter()
    if family != "astra":
        requests = rt["requests"]
        checks = lines(path / "context-checks.jsonl")
        assert (
            requests == lines(path / "usage.jsonl") and len(requests) == len(checks) > 0
        )
        assert rt["thread_sha256"] == thread
        assert rt["tokens"]["totalTokens"] == sum(r["total"] for r in requests)
        offsets = [r["own_steps"] for r in checks]
        assert (
            offsets[0] == 0
            and offsets == sorted(offsets)
            and offsets[-1] <= len(t["steps"])
        )
        for i, (r, c) in enumerate(zip(requests, checks, strict=True)):
            assert r["model"] in (
                [model] if family == "kimi" else [model, "deepseek-v4.1-flash-1214"]
            )
            assert r["effort"] == c["effort"] == effort
            assert (
                c["model"] == model
                and c["thread_sha256"] == thread
                and c["accepted"]
                and c["protocol"] == pins
                and c["request"] == i + 1
            )
            assert r["images"] == 1 + sum(
                "jpg" in s for s in t["steps"][: c["own_steps"]]
            )
            assert r["total"] == r["input"] + r["output"]
        counts.update(requests=len(requests), gated=len(checks))
    _, _, phys, _, _ = audit.check((path, BANK[case]), MODELS[family])
    counts.update(phys)
    return {
        "family": family,
        "ref": ref,
        "thread": thread,
        "public": digest(pins),
        "trace": d.digest(path / "trace.json"),
        "wire": d.digest(path / "wire.jsonl"),
        "versions": [rt[x] for x in ["codex", "rua", "mujoco"]],
        "counts": dict(counts),
    }


def signature(folder):
    selected = [
        f
        for f in folder.rglob("*")
        if f.is_file()
        and (
            f.suffix in {".jpg", ".csv", ".mp4"}
            or f.name
            in {
                "result.json",
                "trace.json",
                "usage.jsonl",
                "context-checks.jsonl",
                "wire.jsonl",
            }
        )
    ]
    return digest({str(f.relative_to(folder)): d.digest(f) for f in selected})


def cached(job):
    # All primary artifacts and both verifier sources must still match after replay.
    from os import getpid
    from pathlib import Path

    family, folder = job
    dest = OUTPUT / "replay-checks" / family / ("-".join(folder.parts[-3:]) + ".json")
    key = digest(
        [
            signature(folder),
            d.digest(Path(__file__)),
            d.digest(Path(audit.__file__)),
            d.digest(PINS),
        ]
    )
    if dest.exists():
        entry = run.read(dest)
        if entry["proof"] == key:
            return entry["result"]
    record = one(job)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(f".{getpid()}.tmp")
    tmp.write_text(json.dumps({"proof": key, "result": record}))
    tmp.replace(dest)
    return record


def check(family, workers=2):
    assert run.read(run.DEFAULT / "private.json") == BANK
    assert digest(plan()) == digest(run.read(OUTPUT / "plan.json"))
    archive = OUTPUT / ("evidence-" + family + ".json")
    jobs = [(family, p) for p in paths(family)]
    assert len(jobs) >= len(TASKS)
    with ProcessPoolExecutor(workers) as pool:
        entries = list(pool.map(cached, jobs))
    assert len({e["thread"] for e in entries}) == len(entries)
    counts = sum((Counter(e["counts"]) for e in entries), Counter())
    if family == "astra":
        prev = run.read(run.DEFAULT / "audit.json")
        assert all(prev[k] == v for k, v in counts.items())
    print(family, dict(counts), flush=True)
    archive.write_text(json.dumps(entries, indent=1))


def manifest(families):
    versions = set()
    threads = set()
    details = []
    totals = {}
    for family in families:
        entries = run.read(OUTPUT / ("evidence-" + family + ".json"))
        assert {e["ref"] for e in entries} == {
            str(p.relative_to(SOURCES[family])) for p in paths(family)
        }
        for e in entries:
            p = SOURCES[family] / e["ref"]
            assert (
                d.digest(p / "trace.json") == e["trace"]
                and d.digest(p / "wire.jsonl") == e["wire"]
            )
            versions.add(tuple(e["versions"]))
            assert e["thread"] not in threads
            threads.add(e["thread"])
            level, case, k = e["ref"].split("/")
            assert e["public"] == digest(PIN[level + "/" + case])
            details.append(
                [
                    NAMES[family],
                    level,
                    case,
                    k,
                    e["public"],
                    e["thread"],
                    e["counts"]["steps"],
                    e["counts"].get("gated"),
                    e["trace"],
                    e["wire"],
                ]
            )
        totals[family] = dict(sum((Counter(e["counts"]) for e in entries), Counter()))
    assert len(versions) == 1
    write_table(
        "isolation.csv",
        [
            "模型",
            "层级",
            "题目",
            "尝试",
            "公开协议指纹",
            "会话摘要",
            "回执数",
            "发送前校验数",
            "轨迹摘要",
            "应用收发摘要",
        ],
        details,
        OUTPUT,
    )
    return {
        "totals": totals,
        "threads": len(threads),
        "versions": next(iter(versions)),
        "tasks": len(TASKS),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="+", choices=ORDER)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    for f in args.names:
        check(f, args.workers)
    print(manifest(args.names))
