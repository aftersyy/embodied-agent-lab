"""Offline process comparisons. Read only the frozen v2 run. No policy calls."""

import copy
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations
from pathlib import Path

import mujoco as mj
import numpy as np

from materials_v2.judge import assess, fact
from materials_v2.motion import Arm, act

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "output" / "benchmark" / "v2-astra-high"
DEST = BASE.parent / "v2-process-review"


def read(p):
    return json.loads(p.read_text())


def get(ref):
    return read(BASE / ref / "trace.json")


def reset(key):
    c = read(BASE / "private.json")[key]
    a = Arm(c)
    q = a.d.qpos.copy()
    a.d.qpos[0] = 1.3
    if not a.carry:
        a.d.qpos[31:] = 0
    mj.mj_forward(a.m, a.d)
    a.d.qpos[:] = q
    mj.mj_forward(a.m, a.d)
    return c, a


def calc(sample):
    ref, perm = sample
    level, key, _ = ref.split("/")
    c, a = reset(key)
    t = get(ref)
    check = perm == tuple(range(4))
    start = a.d.time
    points = [[0.0, 0.0]]
    commands = [[0.0, 0.0]]
    replies = []
    order = []
    records = []

    def emit(r):
        points.append([r["x"], r["y"]])
        commands.append(a.pose[:2].tolist())

    a.emit = emit
    expected = {}
    for s in t["steps"][:4]:
        k, v = fact(s["reply"])
        expected[s["reply"]["site"], k] = v
    observed = {}
    for idx in perm:
        s = t["steps"][idx]
        o = act(a, level, s["args"])
        if check:
            assert dict(o, remaining=3 - len(replies)) == s["reply"]
        replies.append(dict(reply=o))
        pair = fact(o)
        if pair:
            observed[o["site"], pair[0]] = pair[1]
        order.append(
            s["args"]["site"]
            + {"press": "按", "scan": "扫", "weigh": "称"}[s["reply"]["mode"]]
        )
        records.append([*commands[-1], order[-1]])
    assert len(expected) == 4
    complete = assess(c, replies + [t["steps"][-1]])["correct"] and observed == expected

    def length(seq):
        return round(float(np.linalg.norm(np.diff(seq, axis=0), axis=1).sum()), 4)

    return dict(
        ref=ref,
        original=check,
        order=" → ".join(order),
        valid=complete,
        sim_s=round(a.d.time - start, 4),
        tip_xy_mm=length(points),
        cmd_xy_mm=length(commands),
        switches=sum(x[0] != y[0] for x, y in zip(order, order[1:])),
        peak_N=round(a.peak, 4),
        path=[[round(float(v), 2) for v in p] for p in points[::10] + [points[-1]]],
        ends=records,
    )


def delivery(dx):
    key = "D7-04"
    ref = f"L3/{key}/1"
    c, a = reset(key)
    t = get(ref)
    pos = []
    out = None
    for i, s in enumerate(t["steps"][:-1]):
        arg = copy.deepcopy(s["args"])
        if i == 3:
            assert arg["path"][0][0] == 74.2
            arg["path"][0][0] = dx
        out = act(a, "L3", arg)
        if dx == 74.2:
            assert dict(out, remaining=7 - i) == s["reply"]
        pos.append(out["state"]["object_xyz_mm"])
        if i == 3:
            horizontal = out["error_mm"]
    return dict(
        ref=ref,
        original=dx == 74.2,
        dx_mm=dx,
        post_lift_x=pos[2][0],
        error_after_shift_mm=horizontal,
        error_final_mm=out.get("error_mm"),
        peak_N=out["state"]["peak_N"],
        status=out["status"],
        positions=pos,
    )


def tab(p, rows):
    with (DEST / p).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    DEST.mkdir(exist_ok=True, parents=True)
    hold = [delivery(q) for q in [74.2, 75.0]]
    print(hold, flush=True)
    tab("landing.csv", [{k: v for k, v in r.items() if k != "positions"} for r in hold])
    jobs = [
        (f"{lev}/D2-{i:02}/1", p)
        for i in [3, 1, 2, 4]
        for lev in ["L2", "L1"]
        for p in permutations(range(4))
    ]
    groups = {}
    flat = []
    with ProcessPoolExecutor(4) as executor:
        for r in executor.map(calc, jobs):
            flat.append({k: v for k, v in r.items() if k not in {"path", "ends"}})
            l = groups.setdefault(r["ref"], [])
            l.append(r)
            if len(l) == 24:
                feasible = [t for t in l if t["valid"]]
                winner = min(feasible, key=lambda row: (row["sim_s"], row["tip_xy_mm"]))
                print(
                    r["ref"],
                    len(feasible),
                    [
                        (t["order"], t["sim_s"], t["tip_xy_mm"], t["peak_N"])
                        for t in (l[0], winner)
                    ],
                    flush=True,
                )
    tab("routes.csv", flat)
    (DEST / "replay.json").write_text(
        json.dumps(dict(landing=hold, groups=groups), ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
