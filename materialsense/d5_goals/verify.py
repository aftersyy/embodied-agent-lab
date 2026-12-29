"""Offline feasibility and leakage checks. No inference or provider access."""

import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from materials_v2.judge import fact
from materials_v2.motion import Arm, act

from . import LEVELS, _valid, bank, calibrate_reading, diagnose, prompt
from .adapter import episode


def command(level, col, pose):
    if level == "L1":
        return {"site": "A", "skill": ("weigh", "scanX", "deep")[col]}
    mode = ("weigh", "scan", "press")[col]
    if level == "L2":
        return {
            "site": "A",
            "mode": mode,
            "force_N": (1.0, 1.1, 2.4)[col],
            "angle_deg": 0,
            "offset_mm": 0,
            "length_mm": 36,
            "speed_mm_s": 20,
            "hold_ms": 400,
        }
    x, y, z = pose[:3]
    tx, ty, tz = [(0, -66, -1.2), (-18, 0, -1.65), (0, 0, -1.95)][col]
    path = [
        [0, 0, 12 - z, 0, 0, 400],
        [tx - x, ty - y, 0, 0, 0, 700],
        [0, 0, tz - 12, 0, 0, 570],
        [0, 0, 0, 0, 0, 400],
    ]
    if col == 1:
        path.append([36, 0, 0, 0, 0, 1600])
    return {"site": "A", "read": mode, "path": path}


def simulate(c, level):
    arm = Arm(c)
    rows = c["book"].copy()
    steps = []
    for n in range(c["budget"], 0, -1):
        options = _valid(list(rows.values()), n)
        assert len(options) == 1, options
        col = next(iter(options))
        args = command(level, col, arm.pose)
        obs = calibrate_reading(act(arm, level, args))
        steps.append({"args": args, "reply": obs})
        reading = fact(obs)
        assert reading and reading[0] == col, (c["source_id"], level, col, obs)
        if col == 2:
            assert set(obs["reference_depth_mm"]) == {"H", "S"}
        rows = {k: r for k, r in rows.items() if r[col] == reading[1]}
    assert len(rows) == 1
    steps.append({"args": {"answer": next(iter(rows))}, "reply": {"status": "sealed"}})
    return steps


def check():
    cases = bank()
    distribution = Counter()
    pair_groups = defaultdict(set)
    with tempfile.TemporaryDirectory() as tmp:
        for c in cases.values():
            (initial,) = _valid(list(c["book"].values()), c["budget"])
            distribution[c["budget"], initial] += 1
            pair_groups[c["task"]].add(c["expected"])
            for level in LEVELS:
                t = episode(Path(tmp), c, level, None)
                trace = json.loads((t.path / "trace.json").read_text())
                assert (
                    t.config["prompt"]
                    == t.prompt
                    == trace["config"]["prompt"]
                    == prompt(c, level)
                )
                for text in (
                    "先选",
                    "底垫须",
                    "扫纹仅算",
                    "垂直于印线",
                    "K=",
                    "软硬需要",
                    "先按压",
                    "先称重",
                    "先扫纹",
                ):
                    assert text not in t.prompt
                steps = simulate(c, level)
                info = diagnose(c, steps)
                assert (
                    info["passed"]
                    and info["first_reading_valid"]
                    and info["first_method_ok"]
                )
                if c["budget"] == 2:
                    assert info["second_method_ok"]
                    assert not diagnose(c, [steps[0], steps[0], steps[2]])[
                        "second_method_ok"
                    ]
                    assert not diagnose(c, steps[1:])["first_method_ok"]
                assert not diagnose(c, steps[-1:])["passed"]
                assert not diagnose(c, [])["first_method_ok"]
                if initial == 2 and level == "L1":
                    weak = {
                        "args": {"skill": "mid", "site": "A"},
                        "reply": {
                            "status": "measured",
                            "mode": "press",
                            "site": "A",
                            "hold_N": 1.45,
                            "depth_mm": 1.25,
                        },
                    }
                    fail = diagnose(c, [weak] + steps[1:])
                    assert (
                        fail["first_method_ok"]
                        and not fail["first_reading_valid"]
                        and fail["second_method_ok"] is None
                    )
                    assert not diagnose(c, [weak, steps[-1]])["passed"]
    assert all(distribution[b, i] == 2**b for b in (1, 2) for i in range(3))
    assert sorted(map(len, pair_groups.values())) == [2, 2, 2, 4, 4, 4]
    print(
        f"{len(cases)} cases x {len(LEVELS)} levels. Scripted MuJoCo checks passed. No model calls."
    )


if __name__ == "__main__":
    check()
