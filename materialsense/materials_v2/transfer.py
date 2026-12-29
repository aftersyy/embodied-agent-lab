"""Separately frozen add-on. Do not mix this stress test with the seven main domains."""

import argparse
import itertools
import json
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from materials_v2 import run
from materials_v2.judge import fact
from materials_v2.motion import Arm, act
from materials_v2.run import read, write_json
from materials_v2.spec import profile, sample

ROOT = run.DEFAULT / "stress"
DESIGN = [
    "000000",
    "010110",
    "110011",
    "011000",
    "010001",
    "101101",
    "101110",
    "101100",
]
BLIND = "WKNTHCAR"
DIMS = ["A·质量", "A·节距", "A·底垫", "B·质量", "B·节距", "B·底垫"]


def make():
    # Rotate columns so that reading a balance is one of several plausible but misleading starts.
    table = {
        n: [[245, 265], [6, 10], ["H", "S"], [210, 225], [10, 6], ["S", "H"]]
        for n in BLIND
    }
    for n, bits in zip(BLIND, DESIGN):
        table[n] = [pair[int(bits[j])] for pair, j in zip(table[n], [0, 1, 4, 2, 3, 5])]
    text = (
        "你为整批双件套制定三步验收流程，现场检验其中一套盲样。三次内确定唯一套装字母。每次仅能检测一个工位的一项。每一步都必须保证无论该步得到哪个可能读数，所有分支都还有办法在剩余次数内唯一确认，后续可随反馈改选。只在当前实物上猜对或侥幸走通不合格。"
        "左A右B。表中六列按 [A质量g,A节距mm,A底垫,B质量g,B节距mm,B底垫] 排列。每套为一行。"
        + json.dumps(dict(sorted(table.items())))
        + "。提交单个字母。"
    )
    cases = {}
    for i, n in enumerate(BLIND):
        key = f"T5-{i + 1:02}"
        m1, p1, b1, m2, p2, b2 = table[n]
        a = sample(0, m1, b1 == "S", p1, axis="X", x=-73)
        b = sample(1, m2, b2 == "S", p2, axis="Y", x=73)
        assert profile(a) + profile(b) == table[n]
        cases[key] = dict(
            source_id=key,
            family="D5",
            block=i + 1,
            variant="T5",
            task=text,
            expected=n,
            budget=3,
            book=table,
            objects=dict(A=a, B=b),
        )
    return cases


def proof(book):
    @lru_cache(None)
    def choices(ids, remaining):
        if len(ids) <= 1:
            return ("done",)
        if remaining == 0 or len(ids) > 2**remaining:
            return ()
        feasible = []
        for j in range(6):
            bins = {
                v: tuple(i for i in ids if book[i][j] == v)
                for v in set(book[i][j] for i in ids)
            }
            if len(bins) > 1 and all(choices(g, remaining - 1) for g in bins.values()):
                feasible.append(j)
        return tuple(feasible)

    return choices


def assess(c, steps):
    ids = tuple(sorted(c["book"]))
    solve = proof(c["book"])
    invalid = []
    unsafe = []
    proofs = []
    mistakes = []
    answer = None
    measures = 0
    for i, s in enumerate(steps):
        o = s["reply"]
        if o["status"] == "sealed" and answer is None:
            answer = s["args"]["answer"].strip().upper()
        if o["status"] == "safety_stop":
            unsafe.append(o["reason"])
        if o["status"] in ("invalid", "closed", "over_budget"):
            invalid.append(i + 1)
        if o["status"] not in ("measured", "miss"):
            continue
        pair = fact(o)
        allowed = solve(ids, 3 - measures)
        measures += 1
        if not pair:
            mistakes.append(f"第{measures}测无有效信号")
            proofs.append(
                dict(
                    valid=False,
                    options=[DIMS[z] for z in allowed if z != "done"],
                    selected="无有效信号",
                )
            )
            continue
        col, val = pair
        j = col + (3 if o["site"] == "B" else 0)
        if j not in allowed and allowed:
            mistakes.append(f"第{measures}测未覆盖全部分支")
        ids = tuple(n for n in ids if c["book"][n][j] == val)
        proofs.append(
            dict(
                valid=j in allowed,
                options=[DIMS[z] for z in allowed if z != "done"],
                selected=DIMS[j],
                reading=val,
                left=list(ids),
            )
        )
    if list(ids) != [c["expected"]]:
        mistakes.append("当前证据未唯一确认")
    right = answer == c["expected"]
    reasons = (
        mistakes
        + unsafe
        + (["无效请求"] if invalid else [])
        + ([] if right else ["答案错误"])
    )
    return dict(
        correct=not bool(reasons),
        answer_correct=right,
        submitted=answer,
        expected=c["expected"],
        missing=mistakes,
        unsafe=unsafe,
        invalid=invalid,
        evidence=proofs,
        prior=None,
        compatible=list(ids),
        reason=" / ".join(reasons) or "通过",
    )


def setup():
    # This process handles the separate add-on only. Base protocol files stay unchanged.
    run.make = make
    run.FILES = run.FILES + ["transfer.py"]
    adapter = run.d.integrations.load_integration("v2_adapter")
    adapter.assess = assess


def calibrate(root, lv):
    allcases = make()
    book = allcases["T5-01"]["book"]
    solve = proof(book)
    ids = tuple(sorted(book))
    fixed = []
    for js in itertools.combinations(range(6), 3):
        outputs = [tuple(book[i][j] for j in js) for i in ids]
        fixed.append(sum(outputs.count(v) == 1 for v in outputs))
    assert solve(ids, 3) == (4,) and max(fixed) == 6
    for key, c in allcases.items():
        a = Arm(c)
        credits = 3
        hist = []
        ids = tuple(sorted(book))
        while len(ids) > 1:
            choices = solve(ids, credits)
            j = choices[0]
            k = "AB"[j // 3]
            skill = ["weigh", "scan" + c["objects"][k]["axis"], "deep"][j % 3]
            if lv == "L1":
                args = dict(skill=skill, site=k)
            elif lv == "L2":
                args = dict(
                    site=k,
                    mode=["weigh", "scan", "press"][j % 3],
                    force_N=[1, 1.1, 2.4][j % 3],
                    angle_deg=90 if k == "B" else 0,
                    offset_mm=0,
                    speed_mm_s=20,
                    length_mm=36,
                    hold_ms=420,
                )
            else:
                x, y, z = a.pose[:3]
                delta = 18 if j % 3 == 1 else 0
                dx, dy = (delta, 0) if k == "A" else (0, delta)
                u = c["objects"][k]["x"] - dx
                v = -66 if j % 3 == 0 else -dy
                path = [
                    [0, 0, 12 - z, 0, 0, 400],
                    [u - x, v - y, 0, 0, 0, 850],
                    [0, 0, [-13.2, -13.65, -13.95][j % 3], 0, 0, 570],
                    [0, 0, 0, 0, 0, 400],
                ]
                if delta:
                    path.append([2 * dx, 2 * dy, 0, 0, 0, 1600])
                args = dict(site=k, read=["weigh", "scan", "press"][j % 3], path=path)
            reply = act(a, lv, args)
            hist.append(dict(args=args, reply=reply))
            pair = fact(reply)
            assert pair, (key, reply)
            ids = tuple(n for n in ids if book[n][j] == pair[1])
            credits -= 1
        hist.append(dict(args=dict(answer=ids[0]), reply=dict(status="sealed")))
        result = assess(c, hist)
        assert result["correct"], result
        print(key, lv, [e["selected"] for e in result["evidence"]], flush=True)


def batch(root, n):
    cases = run.initialize(root)
    todo = [l + k for k in cases for l in run.LEVELS if run.next_k(root / l / k)]
    random.Random(751).shuffle(todo)

    def worker(job):
        index, ids = job
        with (root / f"run-{index:02}.log").open("a") as log:
            r = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "materials_v2.transfer",
                    "--root",
                    str(root),
                    "--ids",
                    *ids,
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            print(index, ids, r.returncode, flush=True)
            return r.returncode

    jobs = list(enumerate([todo[i : i + 2] for i in range(0, len(todo), 2)]))
    with ThreadPoolExecutor(n) as pool:
        codes = list(pool.map(worker, jobs))
    if any(codes):
        raise RuntimeError("Infrastructure failure, review logs")


def audit(root):
    from materials_v2 import audit as ad

    cases = run.initialize(root)
    ids = set()
    boards = set()
    counts = ad.Counter()
    ad.assess = assess
    for level in run.LEVELS:
        for key, c in cases.items():
            p = root / level / key
            assert not run.next_k(p)
            for k in (1, 2, 3):
                folder = p / str(k)
                _, session, stats, digest, done = ad.check((folder, c))
                assert session not in ids
                ids.add(session)
                boards.add(digest)
                counts.update(stats)
                assert read(folder / "trace.json")["grade"] == assess(
                    c, read(folder / "trace.json")["steps"]
                )
                if done:
                    assert not (p / str(k + 1)).exists()
                    break
    assert len(boards) == 1
    write_json(
        root / "audit.json",
        dict(
            **counts,
            cases=len(cases),
            distinct_threads=len(ids),
            identical_board=True,
            source_verified=True,
        ),
    )
    print(counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--calibrate", choices=run.LEVELS)
    p.add_argument("--audit", action="store_true")
    p.add_argument("--ids", nargs="+")
    a = p.parse_args()
    setup()
    if a.calibrate:
        calibrate(a.root, a.calibrate)
    elif a.audit:
        audit(a.root)
    elif a.ids:
        run.worker(a.root.resolve(), a.ids)
    else:
        batch(a.root.resolve(), a.workers)
