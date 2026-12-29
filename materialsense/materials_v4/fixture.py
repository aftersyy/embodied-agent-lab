"""D9. Two-site pad qualification. Every independent reading is taken in MuJoCo."""

import csv
import itertools
import json
import random
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from materials_v2.motion import Arm, View
from materials_v2.spec import sample
from materials_v3.bank import digest

OUT = Path(__file__).resolve().parents[1] / "output/benchmark/v4"
ROOT = OUT / "assembly"
CURVES = {
    "dev": [(0.80, 750), (1.10, 1500), (1.20, 2250)],
    "shift": [(0.78, 900), (1.04, 1400), (1.16, 2000)],
}
TOOLS = ("scanX", "scanY", "light", "low", "high", "deep")
LOAD = {"light": 0.70, "low": 1.25, "high": 1.85, "deep": 2.20}
GOAL = 1.72
MARGIN = 0.03
TEST = 2.60
LIMIT = 1.50


def dump(file, x):
    file.write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1))


def table(file, rows):
    with file.open("w", encoding="utf-8-sig", newline="") as fp:
        w = csv.DictWriter(
            fp, fieldnames=list(dict.fromkeys(k for r in rows for k in r))
        )
        w.writeheader()
        w.writerows(
            {
                k: json.dumps(v, ensure_ascii=False)
                if isinstance(v, (list, dict))
                else v
                for k, v in r.items()
            }
            for r in rows
        )


def cases():
    # Cross actuator site, hidden response, and two complementary work orders.
    pairs = {}
    for split in CURVES:
        pool = []
        for station, index, req, condition in itertools.product(
            "AB", range(3), (6, 10), ("size", "texture", "pass", "repeat", "foil")
        ):
            width = 12 if condition == "size" else 10
            actual = 16 - req if condition in ("texture", "foil") else req
            peer = 16 - req if condition not in ("repeat", "foil") else req
            pool.append(
                {
                    "split": split,
                    "site": station,
                    "index": index,
                    "req": req,
                    "actual": actual,
                    "width": width,
                    "peer": peer,
                    "condition": condition,
                }
            )
        random.Random(6149 + int(split == "shift")).shuffle(pool)
        for i, x in enumerate(pool):
            pairs[f"{split}-{i + 1:02}"] = x
    return pairs


def plant(c):
    objects = {}
    for s in "AB":
        target = s == c["site"]
        # Decoy has a fixed response independent of the hidden target slope.
        i = c["index"] if target else 1
        h, k = CURVES[c["split"]][i]
        p = c["actual"] if target else c["peer"]
        obj = sample(
            2,
            190,
            False,
            p,
            "X" if s == "A" else "Y",
            "leather",
            -73 if s == "A" else 73,
        )
        obj.update(k=k, h=h)
        objects[s] = obj
    return {"family": "D9", "objects": objects}


@lru_cache(maxsize=2048)
def measure(encoded, site, mode, value):
    # The full two-object scene is part of the key; each independent trial starts from rest.
    rig = Arm(json.loads(encoded))
    if mode == "press":
        r = rig.station(site, mode, value, ms=550)
    else:
        r = rig.station(site, mode, 1.10, value, 36, 20, 0, 450)
    if r["status"] != "measured":
        raise RuntimeError((r, site, mode, value))
    rec = (
        {"force_N": r["hold_N"], "depth_mm": r["depth_mm"]}
        if mode == "press"
        else {"pitch_mm": r["interval_mm"]}
    )
    return {**rec, "peak_N": round(float(rig.peak), 4)}


def observe(c, site, k):
    encoded = json.dumps(plant(c), sort_keys=True)
    if isinstance(k, (float, int)):
        return measure(encoded, site, "press", round(k, 4)).copy()
    if k in LOAD:
        return measure(encoded, site, "press", LOAD[k]).copy()
    return measure(encoded, site, "scan", 0 if k == "scanX" else 90).copy()


def capture(c):
    bank = {s: {k: observe(c, s, k) for k in TOOLS} for s in "AB"}
    return {"bank": bank, "test": observe(c, c["site"], TEST)}


def prepare():
    ROOT.mkdir(exist_ok=True, parents=True)
    scenes = cases()
    templates = {json.dumps(plant(c), sort_keys=True): c for c in scenes.values()}
    print("Templates", len(templates), flush=True)
    # A target can be either site even for the same scene. Include the target in the test key.
    jobs = {
        (k, c["site"]): c
        for c in scenes.values()
        for k in (json.dumps(plant(c), sort_keys=True),)
    }
    with ProcessPoolExecutor(5) as pool:
        cache = dict(zip(jobs, pool.map(capture, jobs.values()), strict=True))
    rows = {}
    for uid, c in scenes.items():
        obj = cache[json.dumps(plant(c), sort_keys=True), c["site"]]
        rows[uid] = obj
        assert (
            abs(
                obj["bank"][c["site"]]["scan" + ("X" if c["site"] == "A" else "Y")][
                    "pitch_mm"
                ]
                - c["actual"]
            )
            < 0.5
        )
    dump(ROOT / "observations.json", rows)
    photos = set()
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "board.jpg"
        for c in templates.values():
            view = View(Arm(plant(c)))
            try:
                view.opening(path)
            finally:
                view.close()
            photos.add(digest(path.read_bytes()))
        assert len(photos) == 1, photos
        (ROOT / "board.jpg").write_bytes(path.read_bytes())
    dump(
        ROOT / "checks.json",
        {
            "configs": len(rows),
            "scenes": len(templates),
            "views": len(photos),
            "image": photos.pop(),
            "contacts_per_scene": 12,
        },
    )
    print("Verified", len(rows), flush=True)


if __name__ == "__main__":
    prepare()
