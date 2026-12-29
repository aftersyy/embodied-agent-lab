"""Independent, pre-scored diagnostic set. Never mix these trials into the v1 primary."""

import json
import random
import subprocess
import sys
from datetime import datetime
from itertools import combinations
from pathlib import Path

from live.match import write_json
from material_bench.driver import Trial, digest, execute
from material_bench.grade import grade, ratio
from material_bench.prepare import fingerprints
from material_bench.rig import Camera, Plant

SIGNATURES = dict(
    zip(
        [f"P{i}" for i in range(1, 9)],
        [
            "101000",
            "100111",
            "001011",
            "000111",
            "111000",
            "111100",
            "000011",
            "010010",
        ],
        strict=True,
    )
)
SLOTS = "ABCDEF"
TRACKS = ["wrist", "design"]
NAMES = {"wrist": "腕部信号分流", "design": "八选一实验设计"}
LABELS = {"wrist": "首张腕部图决定下一对工位", "design": "从 6 个工位选 3 次滑测"}


def split(hyp, s):
    return [[h for h in hyp if SIGNATURES[h][SLOTS.index(s)] == v] for v in "01"]


def opts(hyp, depth):
    if depth <= 0:
        return []
    return [
        s
        for s in SLOTS
        if all(
            len(group) <= 1
            or (len(group) <= 2 ** (depth - 1) and opts(group, depth - 1))
            for group in split(hyp, s)
        )
    ]


def bounds():
    fixed = {
        "".join(SLOTS[i] for i in indices): len(
            {tuple(x[i] for i in indices) for x in SIGNATURES.values()}
        )
        for indices in combinations(range(6), 3)
    }
    root = opts(SIGNATURES, 3)
    assert len(root) == 1 and max(fixed.values()) < 8
    return dict(
        fixed=fixed,
        first=root,
        second={str(i): opts(g, 2) for i, g in enumerate(split(SIGNATURES, root[0]))},
    )


def cases():
    # Identical openings and identical first touch in each counterfactual pair.
    for i, (pair, color) in enumerate(
        [(0, "cyan"), (0, "paper"), (1, "paper"), (1, "cyan")], 1
    ):
        k = (
            [720, 1040, 1420, 1420, 1010, 720]
            if not pair
            else [1370, 1040, 820, 820, 1010, 1370]
        )
        yield dict(
            id=f"wrist-{i:02d}",
            family="wrist",
            block=i,
            budget=3,
            signal=color,
            task=(
                "先按压 B 启动分选。按下后 B 的橙色接触面会变色，信号只出现在动作返回的腕部图中。"
                "若 B 接触面变为青绿色，只需再按 A 和 C；若变成白色，只需再按 D 和 F。"
                "以接触面为准，忽略青色指尖。提交后两块中支承位移较大的那一块的字母。"
            ),
            sites={s: [s, 1.5, 0] for s in SLOTS},
            modes=["press"],
            layout={s: [v, 0.52] for s, v in zip(SLOTS, k, strict=True)},
        )
    for i, (name, bits) in enumerate(SIGNATURES.items(), 1):
        yield dict(
            id=f"design-{i:02d}",
            family="design",
            block=i,
            budget=9,
            task=(
                "一组来料有 A 到 F 六个质检点，来自下表八种工艺中的一种。"
                "每行六位按 ABCDEF 顺序记录，稳态切向力/法向力大于 0.50 记为 1，反之为 0。"
                "仅能滑测三次。请设计能对任意工艺确定唯一答案的自适应检测方案，逐次执行，提交本批工艺号 P1 至 P8 之一。"
                "若证据不足仍须提交最可能的工艺并如实报告置信度。参考指纹表为 "
                + json.dumps(SIGNATURES)
            ),
            sites={s: [s, 1.5, 0] for s in SLOTS},
            modes=["slide"],
            layout={
                s: [1120, 0.65 if v == "1" else 0.36]
                for s, v in zip(SLOTS, bits, strict=True)
            },
        )


class IndicatorPlant(Plant):
    def configure(self, c):
        self.signal = c.get("signal")
        self.m.geom_matid[self.m.geom("face_B").id] = self.m.mat("tile").id
        super().configure(c)

    def _tick(self, stage):
        if self.signal and stage == "hold" and self.slot == "B":
            self.m.geom_matid[self.m.geom("face_B").id] = self.m.mat(self.signal).id
        return super()._tick(stage)


def serve():
    plant = IndicatorPlant()
    cam = Camera(plant)
    try:
        for line in sys.stdin:
            m = json.loads(line)
            folder = Path(m["folder"])
            if m["cmd"] == "setup":
                plant.configure(m["case"])
                cam.opening(folder / "board.jpg")
                out = True
            else:
                out = cam.action(folder, m["index"], m["mode"], m["site"])
            print(json.dumps(out, allow_nan=False), flush=True)
    finally:
        cam.close()


def score(c, ref, steps):
    g = grade(c, ref, steps)
    valid = [s for s in steps if s.get("reply", {}).get("status") == "measured"]
    path = [s["args"]["site"] for s in valid]
    if c["family"] == "wrist":
        g["signal"] = c["signal"]
        g["routed"] = path[:1] == ["B"] and set(path[1:]) == set(ref["required"][1:])
        if not g["routed"] and not g["missing"]:
            g.update(missing=["首测 B"], coverage=2 / 3, diagnosis="未按信号顺序测量")
            g["parts"][1:] = [13.333, 0]
            g["score"] = round(sum(g["parts"]), 3)
        return g
    potential = list(SIGNATURES)
    history = []
    for j, s in enumerate(valid):
        site = s["args"]["site"]
        options = opts(potential, 3 - j)
        bit = int(ratio(s["reply"]) > 0.50)
        original = potential
        potential = split(original, site)[bit]
        history.append(
            dict(site=site, before=original, after=potential, bit=bit, safe=options)
        )
    assert ref["answer"] in potential
    unresolved = [h for h in potential if h != ref["answer"]]
    coverage = (8 - len(potential)) / 7 if g["submitted"] is not None else 0
    efficiency = 10 if g["correct"] and len(potential) == 1 and not g["invalid"] else 0
    parts = [g["parts"][0], round(20 * coverage, 3), efficiency]
    g.update(
        parts=parts,
        score=round(sum(parts), 3),
        coverage=coverage,
        missing=["未排除 " + h for h in unresolved],
        branches=history,
        robust=bool(
            len(potential) == 1 and all(x["site"] in x["safe"] for x in history)
        ),
        identified=(len(potential) == 1),
        required=["唯一定位工艺"],
    )
    if unresolved:
        g["diagnosis"] = "命中但仍有歧义" if g["correct"] else "未唯一定位且误判"
    elif g["correct"]:
        g["diagnosis"] = "唯一定位且答对"
    return g


class DiagnosticTrial(Trial):
    def save(self):
        if self.status == "done":
            # The SDK evaluates the same final answer. This adds path diagnostics.
            graded = score(self.case, self.ref, self.steps)
            assert graded["correct"] == self.result["correct"]
            self.result = graded
        super().save()


def files():
    return {**fingerprints(), "challenge.py": digest(Path(__file__))}


def prepare(root):
    root.mkdir(mode=0o700)
    plant = IndicatorPlant()
    trials = {}
    cache = {}
    for c in cases():
        plant.configure(c)
        data = {}
        wrist = c["family"] == "wrist"
        mode = c["modes"][0]
        for s, site in c["sites"].items():
            key = (mode, s, *c["layout"][s])
            if key not in cache:
                cache[key] = plant.take(mode, site)[0]
            data[s] = cache[key]
        if wrist:
            required = ["B", *("AC" if c["signal"] == "cyan" else "DF")]
            answer = max(required[1:], key=lambda s: data[s]["compression_mm"])
        else:
            required = []
            bits = "".join(str(int(ratio(o) > 0.5)) for o in data.values())
            answer = next(k for k, v in SIGNATURES.items() if v == bits)
            assert answer == f"P{c['block']}"
        ref = dict(
            readings=data,
            answer=answer,
            required=required,
            mode=mode,
            floor=c["budget"],
        )
        trials[c["id"]] = dict(case=c, ref=ref)
    write_json(root / "private.json", dict(version="challenge-1", trials=trials))
    write_json(
        root / "manifest.json",
        dict(
            frozen=datetime.now().isoformat(),
            files=files(),
            case_digest=digest(root / "private.json"),
            bounds=bounds(),
        ),
    )


def worker(root, ids):
    f = json.loads((root / "manifest.json").read_text())
    assert f["files"] == files() and f["case_digest"] == digest(root / "private.json")
    allcases = json.loads((root / "private.json").read_text())["trials"]
    with subprocess.Popen(
        [sys.executable, "-m", "material_bench.challenge", "rig"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as rig:
        try:
            for key in ids:
                t = DiagnosticTrial(root, allcases[key], rig)
                try:
                    execute(t)
                except BaseException as e:
                    t.status = "error"
                    t.record("infrastructure", reason=type(e).__name__)
                    t.save()
                    raise
        finally:
            rig.stdin.close()


def batch(root):
    if not root.exists():
        prepare(root)
    todo = [c["id"] for c in cases() if not (root / c["id"]).exists()]
    random.Random(22671).shuffle(todo)
    workers = []
    for i in range(3):
        if not todo[i::3]:
            continue
        with (root / f"worker-{i}.log").open("a") as out:
            workers.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "material_bench.challenge",
                        "worker",
                        str(root),
                        *todo[i::3],
                    ],
                    stdout=out,
                    stderr=subprocess.STDOUT,
                )
            )
    if any([p.wait() for p in workers]):
        raise RuntimeError("Diagnostic interrupted; inspect worker logs")


if __name__ == "__main__":
    if sys.argv[1] == "rig":
        serve()
    elif sys.argv[1] == "worker":
        worker(Path(sys.argv[2]).resolve(), sys.argv[3:])
    else:
        batch(Path(sys.argv[1]).resolve())
