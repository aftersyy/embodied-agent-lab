"""Render every private twin before releasing only the shared, tared board."""

import json
import tempfile
from pathlib import Path

from materials_v2.motion import Arm, View

from .bank import LEVELS, OUT, brief, digest, make


def build():
    with tempfile.TemporaryDirectory() as tmp:
        rows = []
        for split in ["dev", "transfer"]:
            target = OUT / "boards" / split
            target.mkdir(exist_ok=True, parents=True)
            checked = {}
            for case in make(split).values():
                a = Arm(case["plant"])
                v = View(a)
                path = Path(tmp) / "board.jpg"
                try:
                    v.opening(path)
                finally:
                    v.close()
                block = case["block"]
                data = path.read_bytes()
                sig = digest(data)
                comp = [
                    sig,
                    digest(case["card"]),
                    *[digest(brief(case["card"], l)) for l in LEVELS],
                ]
                assert comp == checked.setdefault(block, comp), block
                board = target / (block + ".jpg")
                if not board.exists() or board.read_bytes() != data:
                    tmp_path = board.with_suffix(".tmp")
                    tmp_path.write_bytes(data)
                    tmp_path.replace(board)
                rows.append(
                    {
                        "split": split,
                        "block": block,
                        "case": case["uid"],
                        "image": sig,
                        "public": comp[1],
                        "instructions": comp[2:],
                    }
                )
            print(
                split, len(checked), len({z[0] for z in checked.values()}), flush=True
            )
    (OUT / "boards" / "audit.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    build()
