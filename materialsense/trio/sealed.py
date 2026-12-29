"""Offline finalization for a sealed submission interrupted by profile cleanup.

Never sends requests, never edits original events. Only the first, fully metered,
sealed exchange is eligible, regardless of success. Replay all public actions via
the SDK. Retain the interrupted SDK archive separately and mark the derived copy.
"""

import os
import shutil
import tempfile
from copy import deepcopy

from kimi_trial.neutral import dynamic_tools, session_config
from kimi_trial.run import simulator
from materials_v2.judge import assess
from materials_v2.run import d, write_json

from .audit import lines, one
from .plan import OUTPUT, run


def replay(src, dst, family):
    level, key, k = dst.parts[-3:]
    t = run.read(src / "trace.json")
    wires = lines(src / "wire.jsonl")
    assert t["status"] == "error" and t["grade"] is None
    assert t["events"][-1]["reason"] == "OSError" and wires[-1]["type"] == "final"
    assert t["steps"][-1]["reply"]["status"] == "sealed"
    assert wires[-1]["data"]["text"] == t["message"]
    assert len(lines(src / "usage.jsonl")) == len(lines(src / "context-checks.jsonl"))
    assert t["runtime"]["calls"] == len(t["steps"])
    case = run.make()[key]
    with tempfile.TemporaryDirectory(prefix="offline-sdk-") as work, simulator() as rig:
        from pathlib import Path

        e = run.Episode(Path(work), case, level, int(k), rig)
        e.robot("setup", case=e.case)
        adapter = d.integrations.load_integration("v2_adapter")
        adapter.active_trial = e
        try:
            with d.Session(session_config(e)) as session:
                assert dynamic_tools(session.tools) == t["config"]["tools"]
                assert d.digest(e.path / "board.jpg") == d.digest(src / "board.jpg")
                for step in t["steps"]:
                    assert step["before"] == e.left
                    s = {
                        k: deepcopy(step[k])
                        for k in ["t", "tool", "id", "args", "before"]
                    }
                    s["cost"] = 0
                    e.steps.append(s)
                    response = session.tools.call(s["tool"], s["args"], timeout=100)
                    assert response.success and not e.fault
                    assert response.obs == step["reply"]
                    s.update(reply=response.obs, end=step["end"])
                    assert s == step
                result = session.finish()
                assert e.result == assess(case, t["steps"])
                assert result.task_success == e.result["correct"] and result.accepted
        finally:
            adapter.active_trial = None
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("uni", "trace.json"))
        shutil.copytree(e.path / "uni", dst / "uni")
        t["grade"] = e.result
        t["status"] = "done"
        t["recovery"] = {
            "mode": "offline_sdk_replay_after_sealed_submission",
            "original_trace_sha256": d.digest(src / "trace.json"),
            "original_wire_sha256": d.digest(src / "wire.jsonl"),
            "source_started": t["started"],
        }
        write_json(dst / "trace.json", t)
    proof = one((family, dst))
    assert proof["wire"] == t["recovery"]["original_wire_sha256"]
    return proof


def recover(family, level, case, k):
    root = OUTPUT / family
    dest = root / "raw" / level / case / str(k)
    other = root / "infrastructure" / level / case
    allsrc = [dest] + list(other.glob(str(k) + "-*"))
    assert all(run.read(p / "trace.json")["status"] == "error" for p in allsrc)
    first = min(allsrc, key=lambda p: run.read(p / "trace.json")["started"])
    keep = root / "sealed-original" / level / case / str(k)
    assert not keep.exists() and not (root / "tasks" / f"{level}-{case}.ok").exists()
    with tempfile.TemporaryDirectory(dir=root, prefix="stage-") as tmp:
        from pathlib import Path

        staged = Path(tmp) / level / case / str(k)
        proof = replay(first, staged, family)
        print(proof["ref"], proof["counts"], flush=True)
        keep.parent.mkdir(exist_ok=True, parents=True)
        first.rename(keep)
        if first != dest:
            dest.rename(other / (str(k) + "-duplicate"))
        staged.rename(dest)
    if run.read(dest / "trace.json")["grade"]["correct"] or int(k) == 3:
        (root / "tasks" / f"{level}-{case}.ok").touch()


if __name__ == "__main__":
    os.umask(0o077)
    recover("deepseek", "L1", "D3-03", 1)
