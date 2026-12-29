"""Quarantine explicitly selected, interrupted attempts only. No grades read."""

import fcntl
import json
import os
import sys
import time

from .protocol import OUTPUT, jobs


def lines(p):
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def quarantine(f, slot):
    root = OUTPUT / f
    assert f in ("astra", "kimi", "deepseek") and slot in {r["slot"] for r in jobs()}
    with (root / "tasks" / slot).open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        src = root / "sessions" / slot
        assert (
            src.exists()
            and not (root / "runs" / (slot + ".json")).exists()
            and not (src / "result.tmp").exists()
        )
        exchanges = lines(src / "log.jsonl")
        assert not any(
            e["kind"] in ("turn", "metered")
            or e.get("reply", {}).get("status") == "sealed"
            or e.get("tool") == "submit"
            for e in exchanges
        )
        held = [
            l
            for log in sorted(root.glob("worker*.log"), key=lambda x: x.stat().st_mtime)
            for l in log.read_text().splitlines()
            if l.startswith("HELD " + slot + " ")
        ]
        assert held, slot
        dest = root / "infrastructure"
        dest.mkdir(exist_ok=True)
        (src / "reason.txt").write_text(held[-1])
        src.rename(dest / (slot + "-" + str(time.time_ns())))
        print(f, held[-1])


if __name__ == "__main__":
    os.umask(0o077)
    for slot in sys.argv[2:]:
        quarantine(sys.argv[1], slot)
