"""Read-only rolling regression check. No intermediate candidate can see this program's output."""

import traceback
from collections import Counter

from process_score import score

from .audit import BANK, SOURCES
from .plan import run
from .score_ext import episode


def verify():
    for m, root in SOURCES.items():
        counter = Counter()
        examples = []
        for p in sorted(root.glob("L*/D*/*/trace.json")):
            t = run.read(p)
            if t["status"] != "done":
                continue
            ref = str(p.parent.relative_to(root))
            c = BANK[p.parts[-3]]
            counter.update(
                samples=1,
                steps=len(t["steps"]),
                passed=t["grade"]["correct"],
                tokens=t["runtime"]["tokens"]["totalTokens"],
            )
            if not t["grade"]["correct"]:
                examples.append((ref, t["grade"]["reason"][:48]))
            try:
                e = episode(ref, c, t)
                if m == "astra":
                    old = score.episode(ref, c, t)
                    assert old == e, ref
                r = [
                    b["score"]
                    for z in e["steps"]
                    for b in z["marks"]
                    if b["code"] == "R1"
                ]
                assert r == [100.0 * int(e["ok"])], r
            except Exception as err:  # noqa: BLE001 -- record all data problems for review
                print(
                    m,
                    ref,
                    type(err).__name__,
                    str(err)[:54],
                    traceback.extract_tb(err.__traceback__)[-1].lineno,
                    flush=True,
                )
                counter["exceptions"] += 1
        print(m, dict(counter), examples[-3:])


if __name__ == "__main__":
    verify()
