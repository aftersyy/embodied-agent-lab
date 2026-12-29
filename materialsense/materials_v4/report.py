"""Sealed, self-contained V4 report and model-independent condition manifest."""

import base64
import json
import random
from collections import defaultdict
from pathlib import Path

from materials_v3.bank import digest

from .assembly import MODES, Assembly
from .fixture import OUT, cases, dump, table
from .match import Match, orders

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((OUT / (name + ".json")).read_text())


def results():
    scenes = cases()
    assembly = read("assembly/traces")
    match = read("match/traces")
    tempo = read("tempo/episodes")
    assert len(assembly) == 1200 and len(match) == 648 and len(tempo) == 140
    temporal = {}
    for k, x in tempo.items():
        m = x["metrics"]
        records = [
            [
                s["observation"]["time_ms"],
                s["observation"].get("sample_ms"),
                s["observation"].get("fingers_N"),
                s["delta_mm"],
                s["reply"]["time_ms"],
                s["reply"]["status"],
            ]
            for s in x["steps"]
        ]
        temporal[k] = {"target": x["start"]["target_N"], "m": m, "rows": records}
    plan = OUT / "plan"
    plan.mkdir(exist_ok=True)
    catalog = []
    groups = defaultdict(list)
    for x in assembly:
        groups[x["key"], x["mode"]].append(x)
    subset = set()
    for split in ("dev", "shift"):
        for cat, index, side, pitch in [
            ("size", 0, "A", 6),
            ("texture", 1, "B", 10),
            ("foil", 2, "A", 10),
            ("pass", 0, "B", 10),
            ("pass", 1, "A", 6),
            ("repeat", 2, "B", 6),
        ]:
            if split == "shift":
                side = "B" if side == "A" else "A"
                pitch = 16 - pitch
            subset.add(
                next(
                    k
                    for k, c in scenes.items()
                    if c["split"] == split
                    and c["index"] == index
                    and c["condition"] == cat
                    and c["site"] == side
                    and c["req"] == pitch
                )
            )
    cards = {}
    for k in scenes:
        for arm in MODES:
            o = Assembly(k, arm).opening()
            assert {r["opening"] for r in groups[k, arm]} == {digest(o)}
            if arm == "A":
                cards[k] = {"order": o["order"], "fixed": o["fixed"]}
            catalog.append(
                {
                    "task": "assembly",
                    "key": k,
                    "mode": arm,
                    "fault": "",
                    "pilot": int(k in subset),
                    "protocol": digest(o),
                }
            )
    mapping = {(x["key"], x["mode"]): x["protocol"] for x in match}
    for k, (_, r, _) in orders().items():
        for mode in ("A", "blank", "B"):
            sig = digest(Match(k, mode).opening())
            assert sig == mapping[k, mode]
            catalog.append(
                {
                    "task": "match",
                    "key": k,
                    "mode": mode,
                    "fault": "",
                    "pilot": int(r[0] == 1),
                    "protocol": sig,
                }
            )
    for x in tempo.values():
        m = x["metrics"]
        catalog.append(
            {
                "task": "tempo",
                "key": m["key"],
                "mode": m["mode"],
                "fault": m["fault"],
                "pilot": 0,
                "protocol": digest(x["start"]),
            }
        )
    random.Random(60019).shuffle(catalog)
    for i, r in enumerate(catalog, 1):
        r["slot"] = f"V4-{i:04d}"
    pilot = [r for r in catalog if r["pilot"]]
    assert len(pilot) == 156 and len(catalog) == 944
    table(plan / "pilot.csv", pilot)
    table(plan / "complete.csv", catalog)
    # Check that a fixed query policy is paired against *identical* D10 evidence.
    tools = Assembly("dev-01").opening()
    photo = tools["image"]
    assert (
        base64.b64decode(photo.split(",")[1])
        == (OUT / "assembly/board.jpg").read_bytes()
    )
    # Drop private hashes and keep step-by-step receipts. No raw sensor files or model histories.
    for r in assembly:
        r.pop("opening")
    for r in match:
        r.pop("protocol")
    mini = {}
    for k in orders():
        mini[k] = next(r["fixed"] for r in match if r["key"] == k and r["mode"] == "A")
    return {
        "proof": read("necessity/summary")["domains"],
        "assembly": read("assembly/summary"),
        "runs": assembly,
        "cards": cards,
        "image": photo,
        "instruction": tools["task"],
        "match": read("match/summary"),
        "matches": match,
        "grid": mini,
        "leather": read("leather/summary"),
        "timing": read("tempo/summary"),
        "windows": temporal,
    }


def main():
    records = results()
    source = (HERE / "view.html").read_text()
    assert source.count("/*DATA*/") == 1
    ss = json.dumps(
        records, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")
    (OUT / "index.html").write_text(source.replace("/*DATA*/", ss))
    files = [p for p in HERE.glob("*") if p.is_file()] + [
        p
        for p in OUT.rglob("*")
        if p.is_file()
        and p.suffix in (".json", ".html", ".csv", ".gz", ".jpg")
        and p.name != "hashes.json"
    ]
    dump(
        OUT / "plan/hashes.json",
        {
            str(p.relative_to(HERE.parent)): digest(p.read_bytes())
            for p in sorted(files)
        },
    )
    print("Verified 944 conditions, 156 pilot rows and", len(files), "files")


if __name__ == "__main__":
    main()
