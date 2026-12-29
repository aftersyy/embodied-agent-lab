"""Freeze a model-independent trial manifest. No model requests, no API credentials."""

import json
import random
from collections import Counter
from pathlib import Path

from .bank import ARMS, LEVELS, OUT, ROOT, digest, make
from .carry import CASES, FAULTS, SENSOR_MODES, CarryEnv
from .core import Episode
from .probe import table


def trials():
    for split in ("dev", "transfer"):
        for key, case in make(split).items():
            d = case["card"]["domain"]
            for level in LEVELS:
                for arm in ARMS:
                    public = Episode(case, level, arm, split).opening()
                    pilot = split == "dev" and (
                        (level == "L1" and d == "D5" and arm == "VMT")
                        or (level == "L1" and d == "D3" and arm in ("VMT", "VT"))
                        or (level == "L2" and d == "D8" and arm in ("VMT", "VM"))
                    )
                    yield {
                        "split": split,
                        "level": level,
                        "key": key,
                        "arm": arm,
                        "fault": "",
                        "sign": "",
                        "force": "",
                        "pose": "",
                        "pilot": int(pilot),
                        "protocol_sha256": digest(public),
                    }
    for key in CASES:
        sign = 1 if int(key[-1]) % 2 else -1
        for force, pose in SENSOR_MODES:
            for fault in FAULTS:
                e = CarryEnv(key, fault, force, pose, sign)
                public = {**e.opening(), "tools": e.tools()}
                pilot = fault in ("clean", "both") and pose
                yield {
                    "split": "dev",
                    "level": "L3",
                    "key": key,
                    "arm": "VMT",
                    "fault": fault,
                    "sign": sign,
                    "force": int(force),
                    "pose": int(pose),
                    "pilot": int(pilot),
                    "protocol_sha256": digest(public),
                }


def main():
    root = OUT / "plan"
    root.mkdir(exist_ok=True)
    rows = list(trials())
    assert len(rows) == 1936
    random.Random(314159).shuffle(rows)
    for i, r in enumerate(rows):
        r["slot"] = f"R{i + 1:04d}"
    pilot = [r for r in rows if r["pilot"]]
    assert len(pilot) == 52
    print(
        "Per model",
        len(rows),
        "pilot",
        len(pilot),
        Counter(r["key"][:2] for r in pilot),
    )
    table(root / "full.csv", rows)
    table(root / "pilot.csv", pilot)
    files = list(Path(__file__).parent.glob("*.py"))
    files.extend(
        ROOT / "materials_v2" / (n + ".py")
        for n in ("motion", "spec", "v2_adapter", "scene", "physics")
    )
    files.extend([root / "pilot.csv", root / "full.csv", OUT / "boards/audit.json"])
    hashes = {str(f.relative_to(ROOT)): digest(f.read_bytes()) for f in sorted(files)}
    (root / "hashes.json").write_text(json.dumps(hashes, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
