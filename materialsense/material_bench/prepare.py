"""Privately calibrate on a separate workbench. Seal the manifest before inference."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

from live.match import write_json
from material_bench.grade import oracle
from material_bench.rig import Plant
from material_bench.spec import VERSION, make_cases

SEALED = (
    "spec.py",
    "grade.py",
    "rig.py",
    "adapter.py",
    "driver.py",
    "prepare.py",
    "../bench.py",
    "../bench.xml",
    "../live/match.py",
    "../live/policy.py",
    "../build_scene.py",
    "../controls.py",
)


def fingerprints():
    return {
        file: hashlib.sha256((Path(__file__).parent / file).read_bytes()).hexdigest()
        for file in SEALED
        if (Path(__file__).parent / file).exists()
    }


def calibrate(dest, seed):
    dest.mkdir(parents=True, exist_ok=False, mode=0o700)
    items = make_cases(seed)
    plant = Plant()
    private = {}
    for c in items:
        if c["family"] in ["repeat", "table", "tight"]:
            parent = private[f"match-{c['block']:02d}"]
            assert c["layout"] == parent["case"]["layout"]
            ref = dict(parent["ref"])
            if c["family"] == "table":
                ref.update(required=[], floor=0)
        else:
            ref = oracle(c, plant)
        private[c["id"]] = {"case": c, "ref": ref}
        print(c["id"], ref["answer"], flush=True)
    for kind in ("match", "repeat", "tight", "table"):
        answers = [
            v["ref"]["answer"] for v in private.values() if v["case"]["family"] == kind
        ]
        assert len(set(answers)) == 3 and "NONE" in answers
    for s in "ABCDEF":
        assert (
            len(
                {
                    p["ref"]["readings"][s]["compression_mm"]
                    for p in private.values()
                    if p["case"]["family"] == "match"
                }
            )
            == 1
        )
    manifest = {
        "version": VERSION,
        "seed": seed,
        "prepared": datetime.now().isoformat(),
        "trials": private,
    }
    write_json(dest / "private.json", manifest)


def freeze(dest):
    fp = fingerprints()
    assert len(fp) == len(SEALED)
    info = {
        "version": VERSION,
        "frozen": datetime.now().isoformat(),
        "files": fp,
        "case_digest": hashlib.sha256((dest / "private.json").read_bytes()).hexdigest(),
    }
    with (dest / "manifest.json").open("x") as f:
        json.dump(info, f, indent=2)
    return info


if __name__ == "__main__":
    import sys

    calibrate(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 61427)
