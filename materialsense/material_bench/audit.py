"""Offline consistency checks. No inference, network or privileged model access."""

import base64
import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import mean
from types import SimpleNamespace

import imageio_ffmpeg
import jsonschema
import numpy as np
from PIL import Image

from bench import Action, report
from live.match import EFFORT, MODEL, write_json
from material_bench import challenge
from material_bench.driver import digest
from material_bench.grade import grade
from material_bench.prepare import fingerprints
from material_bench.publish import build
from material_bench.spec import BASE, COST, GUIDE, PRIMARY, public


def frame(data, path, size):
    assert data.startswith("data:image/jpeg;base64,")
    assert base64.b64decode(data.split(",", 1)[1], validate=True) == path.read_bytes()
    with Image.open(path) as im:
        assert im.size == size
        im.verify()


def motion(folder, c, n, s):
    key = s["args"]["site"]
    slot, force, _ = c["sites"][key]
    action = Action(slot, "index", s["tool"], force)
    assert s["csv"] == f"{n:02d}-{action.mode}-{action.sample}.csv"
    with (folder / s["csv"]).open() as f:
        rows = [
            SimpleNamespace(
                **{k: float(v) if k != "stage" else v for k, v in row.items()}
            )
            for row in csv.DictReader(f)
        ]
    assert np.allclose(np.diff([r.time_s for r in rows]), 0.005, atol=1e-7)
    r = report(action, rows)
    assert (
        r["other_contacts"] == 0
        and abs(r["press_N"] - force) < 0.055
        and r["max_N"] <= 1.35 * force
        and r["min_reading_N"] >= 0.8 * force
    )
    assert r["final_N"] < 0.01
    assert action.mode != "slide" or (
        r["slide_mm"] >= 4 and r["normal_N"] > 0.8 * force
    )
    for key, field, tol in [
        ("hold_N", "press_N", 0.000501),
        ("compression_mm", "compression_mm", 0.005001),
        ("normal_N", "normal_N", 0.000501),
        ("tangent_N", "tangent_N", 0.000501),
    ]:
        if s["reply"].get(key) is not None:
            assert abs(s["reply"][key] - r[field]) <= tol
    assert np.allclose(
        s["series"],
        [[v.time_s, v.normal_N, v.tangent_N, v.travel_mm] for v in rows[::5]],
        rtol=0,
        atol=0.000501,
    )
    reader = imageio_ffmpeg.read_frames(str(folder / s["video"]))
    meta = next(reader)
    assert meta["size"] == (720, 448) and meta["fps"] == 12
    count = sum(1 for _ in reader)
    assert count == (len(rows) + 31) // 32
    return len(rows), count


def trial(folder, pair, diag, stats):
    c, ref = pair["case"], pair["ref"]
    r = json.loads((folder / "trace.json").read_text())
    cfg, rt = r["config"], r["runtime"]
    assert (
        r["status"] == "done"
        and r["id"] == c["id"]
        and rt["model"] == MODEL
        and rt["effort"] == EFFORT
    )
    assert rt["provider"] == "openai" and rt["isolatedDynamicTools"] and rt["ephemeral"]
    assert any(
        x["event"] == "turn" and x["status"] == "completed" for x in r["events"]
    ) or any(x["event"] == "call_limit" for x in r["events"])
    assert cfg["prompt"] == public(c, ref["readings"])
    messages = [
        json.loads(line) for line in (folder / "wire.jsonl").read_text().splitlines()
    ]
    assert [m["type"] for m in messages] == [
        "thread/start",
        "turn/start",
        *(["call", "reply"] * len(r["steps"])),
        "final",
    ]
    start, turn = messages[0]["data"], messages[1]["data"]
    assert (
        start["model"] == turn["model"] == MODEL
        and not start["allowProviderModelFallback"]
        and turn["effort"] == EFFORT
    )
    assert (
        start["sandbox"] == "read-only"
        and start["isolatedDynamicTools"]
        and start["environments"] == []
        and start["ephemeral"]
    )
    assert (
        start["baseInstructions"] == cfg["base"] == BASE
        and start["developerInstructions"] == cfg["developer"] == GUIDE
    )
    assert turn["input"][0]["text"] == cfg["prompt"]
    assert start["dynamicTools"] == cfg["tools"]
    schemas = {x["name"]: x["inputSchema"] for x in cfg["tools"]}
    assert set(schemas) == {"observe", "submit", *c["modes"]}
    assert len(turn["input"]) == 1 + (c["family"] != "table")
    if c["family"] != "table":
        frame(turn["input"][1]["url"], folder / "board.jpg", (544, 384))
        assert cfg["board_digest"] == digest(folder / "board.jpg")
        stats["opening_images"] += 1
    spent = 0
    history = []
    slides = 0
    for n, s in enumerate(r["steps"], 1):
        stats["calls"] += 1
        name, args, o = s["tool"], s["args"], s["reply"]
        call, reply = messages[n * 2]["data"], messages[n * 2 + 1]["data"]
        params = call["params"]
        assert params["threadId"] == turn["threadId"] and call["id"] == reply["id"]
        assert (
            params["callId"] == s["id"]
            and params["tool"] == name
            and params["arguments"] == args
        )
        content = reply["result"]["contentItems"]
        assert content[0]["type"] == "inputText" and json.loads(content[0]["text"]) == o
        assert len(content) == 1 + int(bool(s["cost"]))
        if o["status"] != "invalid":
            jsonschema.validate(args, schemas[name])
        assert s["before"] == c["budget"] - spent
        assert s["cost"] == (
            COST[name] if o["status"] in {"measured", "missing_tangent"} else 0
        )
        spent += s["cost"]
        assert o["remaining"] == c["budget"] - spent >= 0
        if s["cost"]:
            stats["actions"] += 1
            slides += name == "slide"
            obs = dict(ref["readings"][args["site"]])
            if name == "press":
                obs = {key: obs[key] for key in ["hold_N", "compression_mm"]}
            missing = name == "slide" and slides == c.get("drop_at")
            if missing:
                obs["tangent_N"] = None
                stats["masked"] += 1
            expected = dict(
                status="missing_tangent" if missing else "measured",
                site=args["site"],
                mode=name,
                **obs,
                remaining=o["remaining"],
            )
            history.append(expected)
            assert expected == o, (folder, n, expected, o)
            assert content[1]["type"] == "inputImage"
            frame(content[1]["imageUrl"], folder / s["jpg"], (480, 320))
            assert s["image_digest"] == digest(folder / s["jpg"])
            nr, nf = motion(folder, c, n, s)
            stats["sensor_rows"] += nr
            stats["decoded_frames"] += nf
        elif o["status"] == "history":
            assert o == {
                "status": "history",
                "remaining": c["budget"] - spent,
                "measurements": history,
            }
        elif o["status"] == "sealed":
            assert o["answer"] == args["answer"]
            assert set(o) == {"status", "answer", "remaining"}
    assert messages[-1]["data"]["text"] == r["message"]
    assert len(r["steps"]) == rt["calls"] <= 20
    assert (challenge.score if diag else grade)(c, ref, r["steps"]) == r["grade"]
    (result,) = folder.glob("uni/*/result.json")
    assert json.loads(result.read_text())["task_success"] == r["grade"]["correct"]
    stats["trials"] += 1
    stats["tokens"] += rt["tokens"]["totalTokens"]
    stats["cached_inputs"] += rt["tokens"]["cachedInputTokens"]
    return r, turn["threadId"]


def audit(root):
    if not __debug__:
        raise ValueError("Run without -O")
    stats = Counter()
    trials = {}
    threads = set()
    for folder, diag in [(root, False), (root / "challenge", True)]:
        if diag and not folder.exists():
            continue
        manifest = json.loads((folder / "manifest.json").read_text())
        assert manifest["files"] == (challenge.files() if diag else fingerprints())
        assert manifest["case_digest"] == digest(folder / "private.json")
        for key, p in json.loads((folder / "private.json").read_text())[
            "trials"
        ].items():
            print("checking", key, flush=True)
            r, tid = trial(folder / key, p, diag, stats)
            assert datetime.fromisoformat(
                manifest["frozen"]
            ).astimezone() < datetime.fromisoformat(r["started"])
            assert tid not in threads
            threads.add(tid)
            trials[key] = r
    for i in (1, 2, 3):
        a, b = [trials[f"{fam}-{i:02d}"] for fam in ("match", "repeat")]
        assert a["config"] == b["config"]
    if "wrist-01" in trials:
        for i in (1, 3):
            a, b = [trials[f"wrist-{j:02d}"] for j in (i, i + 1)]
            assert a["config"] == b["config"]
            if all(t["steps"][0]["args"].get("site") == "B" for t in (a, b)):
                assert a["steps"][0]["reply"] == b["steps"][0]["reply"]
                assert a["steps"][0]["image_digest"] != b["steps"][0]["image_digest"]
    primary = [r for r in trials.values() if r["family"] in PRIMARY]
    result = dict(
        stats,
        verified=True,
        threads=len(threads),
        mean_primary_s=round(mean(r["duration"] for r in primary), 2),
        primary_calls=sum(len(r["steps"]) for r in primary),
        correct=sum(r["grade"]["correct"] for r in trials.values()),
        checked_at=datetime.now().astimezone().isoformat(),
    )
    write_json(root / "audit.json", result)
    build(root)
    print(result)


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
