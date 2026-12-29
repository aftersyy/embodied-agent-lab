"""Re-run the recorded control signals in MuJoCo without another model request."""

import argparse
import base64
import collections
import csv
import json
import math
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import imageio_ffmpeg
import jsonschema
import numpy as np
from PIL import Image

from levels import l2, l3
from levels.report import LEVELS, build, load
from levels.run import DEFAULT, EFFORT, MODEL, d, filemap, passed
from live.match import write_json
from material_bench.grade import grade
from material_bench.rig import Plant
from material_bench.spec import public


def pic(url, p):
    assert url.startswith("data:image/jpeg;base64,")
    assert base64.b64decode(url.split(",", 1)[1], validate=True) == p.read_bytes()
    with Image.open(p) as im:
        im.verify()


def verify(root, level):
    manifest = load(root / level / "manifest.json")
    assert manifest["source"] == filemap(level)
    assert manifest["cases"] == d.digest(root / "private.json")
    impl = {"L2": l2, "L3": l3}.get(level)
    station = impl.Controller() if impl else Plant()
    stats = collections.Counter()
    threads = []
    rows = []
    for key, pair in load(root / "private.json")["trials"].items():
        print("replay", level, key, flush=True)
        c = pair["case"]
        last = None
        attempts = sorted((root / level / key).glob("*/trace.json"))
        assert 0 < len(attempts) <= 3
        for idx, trace in enumerate(attempts, 1):
            assert trace.parent.name == str(idx) and not last
            r = load(trace)
            t = r["runtime"]
            config = r["config"]
            assert (
                r["status"] == "done"
                and r["family"] == c["family"]
                and r["block"] == c["block"]
            )
            assert datetime.fromisoformat(r["started"]) > datetime.fromisoformat(
                manifest["frozen"]
            )
            assert (
                t["model"] == MODEL
                and t["effort"] == EFFORT
                and t["provider"] == "openai"
            )
            assert (
                t["ephemeral"]
                and t["isolatedDynamicTools"]
                and t["calls"] == len(r["steps"])
            )
            assert len(r["steps"]) <= 20
            usage = t["tokens"]
            assert (
                usage["totalTokens"] == usage["inputTokens"] + usage["outputTokens"]
                and 0 <= usage["cachedInputTokens"] <= usage["inputTokens"]
            )
            assert any(
                e["event"] == "turn"
                and e["status"] == "completed"
                or e["event"] == "call_limit"
                for e in r["events"]
            )
            home = trace.parent
            messages = [
                json.loads(x) for x in (home / "wire.jsonl").read_text().splitlines()
            ]
            assert [x["type"] for x in messages] == [
                "thread/start",
                "turn/start",
                *(["call", "reply"] * len(r["steps"])),
                "final",
            ]
            setup, turn = [m["data"] for m in messages[:2]]
            assert (
                not setup["allowProviderModelFallback"]
                and setup["isolatedDynamicTools"]
                and setup["ephemeral"]
            )
            assert setup["model"] == turn["model"] == MODEL and turn["effort"] == EFFORT
            assert (
                setup["baseInstructions"] == config["base"]
                and setup["developerInstructions"] == config["developer"]
            )
            assert setup["dynamicTools"] == config["tools"]
            schemas = {x["name"]: x["inputSchema"] for x in setup["dynamicTools"]}
            assert set(schemas) == {
                "observe",
                "submit",
                *(["drive"] if level == "L3" else c["modes"]),
            }
            assert (
                turn["input"][0]["text"]
                == config["prompt"]
                == (impl.prompt(c) if impl else public(c))
            )
            pic(turn["input"][1]["url"], home / "board.jpg")
            assert config["board_digest"] == d.digest(home / "board.jpg")
            threads.append(turn["threadId"])
            station.configure(c)
            if impl:
                station.prepare(c)
            balance = c["budget"]
            prior = 0
            slides = 0
            for j, s in enumerate(r["steps"], 1):
                assert prior <= s["t"] <= s["end"] <= r["duration"]
                prior = s["end"]
                call, response = [m["data"] for m in messages[2 * j : 2 * j + 2]]
                req = call["params"]
                content = response["result"]["contentItems"]
                tool, args, o = s["tool"], s["args"], s["reply"]
                assert (
                    req["threadId"] == turn["threadId"]
                    and req["tool"] == tool
                    and req["arguments"] == args
                    and req["callId"] == s["id"]
                    and call["id"] == response["id"]
                )
                assert o == json.loads(content[0]["text"]) and s["before"] == balance
                assert len(content) == 1 + int(bool(s.get("jpg")))
                if o["status"] != "invalid":
                    jsonschema.validate(args, schemas[tool])
                stats["calls"] += 1
                stats[o["status"]] += 1
                if tool == "drive":
                    stats["segments"] += len(args["path"])
                    stats["yaw_nonzero"] += sum(x[3] != 0 for x in args["path"])
                    stats["finger_nonzero"] += sum(x[4] != 0 for x in args["path"])
                if tool == "submit":
                    assert o["answer"] == args["answer"]
                if s.get("csv"):
                    stats["actions"] += 1
                    assert s["image_digest"] == d.digest(home / s["jpg"])
                    pic(content[1]["imageUrl"], home / s["jpg"])
                    observed = []
                    if impl:
                        real = station.execute(
                            tool, args, lambda fr, *_: observed.append(fr)
                        )
                    else:
                        obs, act, observed = station.take(
                            tool, c["sites"][args["site"]]
                        )
                        real = dict(
                            **obs, site=args["site"], mode=tool, status="measured"
                        )
                    if real.get("mode") == "slide" and real["status"] == "measured":
                        slides += 1
                        if slides == c.get("drop_at"):
                            real.update(tangent_N=None, status="missing_tangent")
                    assert s["cost"] == (
                        {"press": 1, "slide": 3}.get(real.get("mode"), 0)
                    )
                    balance -= s["cost"]
                    assert balance >= 0 and o == dict(**real, remaining=balance), (
                        home,
                        j,
                        real,
                        o,
                    )
                    with (home / s["csv"]).open() as f:
                        log = list(csv.DictReader(f))
                    assert len(log) == len(observed)
                    fields = [k for k in vars(observed[0]) if k != "stage"]
                    actual = np.array([[float(rec[k]) for k in fields] for rec in log])
                    orig = np.array(
                        [[getattr(fr, k) for k in fields] for fr in observed]
                    )
                    assert np.allclose(actual, orig, rtol=0, atol=5.1e-8)
                    assert np.allclose(np.diff(actual[:, 0]), 0.005)
                    stats["samples"] += len(log)
                    video = imageio_ffmpeg.read_frames(str(home / s["video"]))
                    meta = next(video)
                    assert meta["size"] == (720, 448)
                    frames = sum(1 for _ in video)
                    assert frames == math.ceil(len(log) / (16 if impl else 32))
                    stats["video_frames"] += frames
            g = (impl.assess if impl else grade)(c, pair["ref"], r["steps"])
            assert g == r["grade"]
            (outcome,) = home.glob("uni/*/result.json")
            assert load(outcome)["task_success"] == g["correct"]
            assert messages[-1]["data"]["text"] == r["message"]
            last = passed(r)
            stats["sessions"] += 1
            stats["tokens"] += usage["totalTokens"]
            rows.append((key, idx, usage["totalTokens"], r["duration"], last))
        assert last or len(attempts) == 3
    with (root / "attempts.csv").open(encoding="utf-8-sig") as f:
        table = [
            (
                x["题号"],
                int(x["尝试序号"]),
                int(x["总Token"]),
                float(x["累计秒"]),
                x["是否通过"] == "True",
            )
            for x in csv.DictReader(f)
            if x["层级"] == level
        ]
    assert rows == table
    write_json(root / level / "audit.json", dict(stats=stats, threads=threads))


def audit(root):
    if not __debug__:
        raise ValueError("Assertions must be on")
    summary = build(root)
    assert summary["n"] == summary["size"] == 63
    procs = [
        subprocess.Popen(
            [sys.executable, "-m", "levels.audit", "--level", l, "--root", str(root)]
        )
        for l in LEVELS
    ]
    assert [p.wait() for p in procs] == [0] * 3
    stats = collections.Counter()
    tids = []
    for item in summary["totals"]:
        r = load(root / item["level"] / "audit.json")
        for k in ("actions", "tokens", "calls"):
            assert r["stats"][k] == item[k]
        stats.update(r["stats"])
        tids.extend(r["threads"])
    assert len(set(tids)) == len(tids) == stats["sessions"]
    write_json(root / "audit.json", dict(**stats, verified=True, verified_at=d.now()))
    build(root)
    print(dict(stats))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=DEFAULT)
    ap.add_argument("--level", choices=list(LEVELS))
    a = ap.parse_args()
    if a.level:
        verify(a.root, a.level)
    else:
        audit(a.root)
