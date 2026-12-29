"""Re-run sealed actions without a model. Compare each physical timestep and visible exchange."""

import argparse
import csv
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import imageio_ffmpeg
import mujoco as mj
from PIL import Image

from materials_v2.judge import assess
from materials_v2.motion import Arm, act, nums
from materials_v2.run import (
    DEFAULT,
    EFFORT,
    LEVELS,
    MODEL,
    d,
    initialize,
    prompt,
    read,
    tools,
    write_json,
)


def check(job, identity=(MODEL, EFFORT, "openai")):
    model, effort, provider = identity
    p, c = job
    level, key, k = p.parts[-3:]
    t = read(p / "trace.json")
    assert t["status"] == "done"
    assert t["runtime"]["level"] == level and t["runtime"]["case"] == key
    wires = [json.loads(z) for z in (p / "wire.jsonl").read_text().splitlines()]
    assert [r["type"] for r in wires] == ["thread/start", "turn/start"] + [
        "call",
        "reply",
    ] * len(t["steps"]) + ["final"]
    runtime = t["runtime"]
    cfg = t["config"]
    setup = wires[0]["data"]
    turn = wires[1]["data"]
    assert (
        setup["model"] == turn["model"] == runtime["model"] == model
        and turn["effort"] == runtime["effort"] == effort
    )
    assert (
        runtime["provider"] == provider
        and runtime["isolatedDynamicTools"]
        and runtime["ephemeral"]
    )
    assert (
        setup["isolatedDynamicTools"]
        and setup["ephemeral"]
        and not setup["environments"]
        and setup["sandbox"] == "read-only"
    )
    assert not setup["allowProviderModelFallback"]
    assert setup["dynamicTools"] == cfg["tools"]
    assert set(tools(c, level)) == {x["name"] for x in cfg["tools"]}
    assert (
        setup["baseInstructions"] == cfg["base"] == d.BASE
        and setup["developerInstructions"] == cfg["developer"] == d.GUIDE
    )
    assert turn["input"][0]["text"] == cfg["prompt"] == prompt(c, level)
    assert len(turn["input"]) == 2 and turn["input"][1]["url"] == d.image_url(
        p / "board.jpg"
    )
    assert d.digest(p / "board.jpg") == cfg["board_digest"]
    Image.open(p / "board.jpg").verify()
    usage = runtime["tokens"]
    assert (
        usage["totalTokens"] == usage["inputTokens"] + usage["outputTokens"]
        and usage["inputTokens"] >= usage["cachedInputTokens"]
    )
    assert len(t["steps"]) == runtime["calls"] <= 20 and t["duration"] > 0
    sdk = read(next(p.glob("uni/*/result.json")))
    assert sdk["task_success"] == t["grade"]["correct"] and sdk["accepted"]
    assert assess(c, t["steps"]) == t["grade"]
    a = Arm(c)
    q = a.d.qpos.copy()
    a.d.qpos[0] = 1.3
    if not a.carry:
        a.d.qpos[31:] = 0
    mj.mj_forward(a.m, a.d)
    a.d.qpos[:] = q
    mj.mj_forward(a.m, a.d)
    left = c["budget"]
    counts = Counter(sessions=1, steps=len(t["steps"]), tokens=usage["totalTokens"])
    for i, s in enumerate(t["steps"]):
        call = wires[2 + 2 * i]["data"]
        reply = wires[3 + 2 * i]["data"]
        req = call["params"]
        args = req["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        assert (
            req["threadId"] == turn["threadId"]
            and req["callId"] == s["id"]
            and req["tool"] == s["tool"]
            and args == s["args"]
        )
        assert (
            call["id"] == reply["id"]
            and s["before"] == left
            and s["t"] <= s["end"] <= t["duration"]
        )
        left -= s["cost"]
        assert left >= 0
        visible = reply["result"]["contentItems"]
        assert json.loads(visible[0]["text"]) == s["reply"]
        assert len(visible) == (2 if "jpg" in s else 1)
        if "jpg" not in s:
            continue
        assert s["reply"]["remaining"] == left
        assert visible[1]["imageUrl"] == d.image_url(p / s["jpg"]) and s[
            "image_digest"
        ] == d.digest(p / s["jpg"])
        Image.open(p / s["jpg"]).verify()
        counts["actions"] += 1
        with (p / s["csv"]).open() as f:
            records = csv.reader(f)
            head = next(records)
            points = []
            n = 0

            def emit(row):
                nonlocal n
                values = {
                    **row,
                    **dict(zip(("cmd_x", "cmd_y", "cmd_z", "yaw", "hand"), a.pose)),
                    **{"q" + str(i): x for i, x in enumerate(a.d.qpos[:31])},
                }
                assert list(values) == head
                line = next(records)
                assert line == [
                    z if isinstance(z, str) else str(round(float(z), 7))
                    for z in values.values()
                ], (p, i, n)
                if n % 4 == 0:
                    points.append(
                        nums(
                            [
                                row["t"],
                                row["F"],
                                row["F2"],
                                row.get("obj_z", row.get("sink")),
                            ]
                        )
                    )
                n += 1

            a.emit = emit
            obs = act(
                a,
                level,
                {k: v for k, v in args.items() if k not in ("basis", "intent")},
            )
            assert dict(obs, remaining=left) == s["reply"], (p, obs, s["reply"])
            assert next(records, None) is None and points == s["series"]
        counts["sensor_rows"] += n
        frames, _ = imageio_ffmpeg.count_frames_and_secs(str(p / s["video"]))
        assert frames == (n + 19) // 20
        counts["frames"] += frames
    assert wires[-1]["data"]["text"] == t["message"]
    return p, turn["threadId"], counts, cfg["board_digest"], t["grade"]["correct"]


def audit(root, watch=False, threads=2):
    cases = initialize(root)
    ids = set()
    seen = set()
    counts = Counter()
    boards = {}
    passed = set()
    with ProcessPoolExecutor(threads) as pool:
        while True:
            jobs = []
            for p in sorted(root.glob("L?/D*-??/?/trace.json")):
                if p.parent in seen:
                    continue
                t = read(p)
                if t["status"] == "done":
                    jobs.append((p.parent, cases[p.parent.parent.name]))
            for p, thread, statistics, digest, done in pool.map(check, jobs):
                assert thread not in ids
                ids.add(thread)
                seen.add(p)
                counts.update(statistics)
                level, key, k = p.parts[-3:]
                assert key not in boards or boards[key] == digest, (
                    key,
                    digest,
                    boards[key],
                )
                boards[key] = digest
                if done or k == "3":
                    passed.add((level, key))
            if jobs:
                print(len(passed), "closed", dict(counts), flush=True)
            if len(passed) == len(LEVELS) * len(cases):
                break
            if not watch:
                raise RuntimeError("Incomplete data")
            time.sleep(4)
    for l in LEVELS:
        for key in cases:
            folder = root / l / key
            hist = [read(p / "trace.json") for p in sorted(folder.glob("[123]"))]
            assert len(hist) in (1, 2, 3) and all(
                not t["grade"]["correct"] for t in hist[:-1]
            )
            assert hist[-1]["grade"]["correct"] or len(hist) == 3
    for start in [1, 3, 5, 7]:
        assert len({boards[f"D3-{i:02}"] for i in range(start, start + 2)}) == 1
    for start in [1, 5, 9]:
        assert len({boards[f"D5-{i:02}"] for i in range(start, start + 4)}) == 1
    assert len({boards[k] for k in boards if k.startswith("D3-")}) == 4
    result = dict(
        **counts,
        paired_units=len(passed),
        cases=len(cases),
        distinct_threads=len(ids),
        data_checked="Codex application I/O, SDK outcome, full re-simulation and per-row sensor + joint logs, image identity and decoded video frame counts",
        D3_same_skin_pairs=4,
        D5_same_board_groups=3,
        source_verified=True,
    )
    write_json(root / "audit.json", result)
    print(result, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=DEFAULT)
    p.add_argument("--watch", action="store_true")
    p.add_argument("--threads", type=int, default=2)
    args = p.parse_args()
    audit(args.root, args.watch, args.threads)
