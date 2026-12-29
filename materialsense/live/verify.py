"""Recompute returned measurements and timing from the actual recorded episode."""

import json
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from live.match import COST, LIMIT, MODEL, write_json


def audit(folder):
    run = json.loads((folder / "run.json").read_text())
    events = [json.loads(x) for x in (folder / "events.jsonl").read_text().splitlines()]
    assert run["mode"] == "live_codex"
    runtime = run["runtime"]
    assert runtime["model"] == MODEL and runtime["isolatedDynamicTools"]
    requests = [e for e in events if e["type"] == "tool_call"]
    assert (
        len({r["call_id"] for r in requests})
        == len(requests)
        == runtime["dynamic_calls"]
    )
    actions = run["actions"]
    commands = [e for e in events if e["type"] == "decision"]
    readings = [e for e in events if e["type"] == "reading"]
    balance = LIMIT
    prev = 0
    samples = 0
    for a, c, r in zip(actions, commands, readings, strict=True):
        assert c["s"] > prev and c["s"] < r["s"]
        prev = r["s"]
        assert (
            c["tool"] == a["tool"]
            and c["sample"] == a["sample"]
            and c["intent"].strip()
        )
        balance -= COST[a["tool"]]
        assert balance == a["remaining"] == c["remaining"] >= 0
        sensor_file = (
            folder / "sensors" / f"{a['step']:02d}-{a['tool']}-{a['sample']}.csv"
        )
        seq = np.genfromtxt(
            sensor_file, delimiter=",", names=True, dtype=None, encoding="utf-8"
        )
        assert not np.any(seq["other_contacts"])
        assert np.allclose(np.diff(seq["time_s"]), 0.005)
        samples += len(seq)
        hold = seq[seq["stage"] == "hold"][-50:]
        assert a["status"] == "measured"
        assert abs(hold["travel_mm"].mean() - a["compression_mm"]) <= 0.005001
        assert abs(hold["normal_N"].mean() - a["hold_N"]) <= 0.005001
        if a["tool"] == "slide":
            stable = seq[seq["stage"] == "slide"][80:-10]
            assert abs(stable["tangent_N"].mean() - a["tangent_N"]) <= 0.005001
            assert abs(stable["normal_N"].mean() - a["normal_N"]) <= 0.005001
            assert a["ratio"] == round(a["tangent_N"] / a["normal_N"], 4)
    assert run["submission"]["s"] > prev
    assert LIMIT - balance == run["verdict"]["spent"]
    assert len(list((folder / "uni").glob("*/result.json"))) == 1
    frames, seconds = imageio_ffmpeg.count_frames_and_secs(str(folder / "session.mp4"))
    assert (
        abs(seconds - run["video_duration_s"]) < 0.15
        and seconds > run["submission"]["s"]
    )
    report = {
        "model": MODEL,
        "tool_calls": len(requests),
        "actions": len(actions),
        "sensor_rows": samples,
        "all_sensor_summaries_reproduced": True,
        "non_target_contacts": 0,
        "budget_spent": LIMIT - balance,
        "frames": frames,
        "video_seconds": seconds,
        "video_covers_submission": True,
    }
    write_json(folder / "verification.json", report)
    print(report)


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
