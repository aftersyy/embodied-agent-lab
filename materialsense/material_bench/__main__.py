"""Explicit live rerun. The default only opens a completed local replay."""

import argparse
import contextlib
import io
import subprocess
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

from material_bench import challenge
from material_bench.audit import audit
from material_bench.batch import batch
from material_bench.prepare import calibrate, freeze
from material_bench.publish import build


def run():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--run",
        action="store_true",
        help="Run new trials on the signed-in Codex account. Uses model quota.",
    )
    ap.add_argument(
        "--workers",
        type=int,
        choices=[1, 2, 3],
        default=1,
        help="Concurrent independent core sessions",
    )
    ap.add_argument("--seed", type=int, default=61427)
    ap.add_argument(
        "--challenge",
        action="store_true",
        help="Also run the independent 12-trial challenge with up to 3 workers",
    )
    ap.add_argument(
        "--out", type=Path, help="Directory for replay or a new, non-existing run"
    )
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()
    name = datetime.now().strftime("astra-%Y%m%d-%H%M%S-%f") if a.run else "v1-astra"
    root = (a.out or Path("output/benchmark") / name).resolve()

    def show():
        if not a.no_open:
            webbrowser.open((root / "index.html").as_uri())
        print(root / "index.html", flush=True)

    if not a.run:
        if not (root / "index.html").is_file():
            ap.error("Replay not found")
        show()
        return
    if root.exists():
        ap.error("Live trials require a new output directory")
    print("Calibrating MuJoCo and freezing the protocol...", flush=True)
    with contextlib.redirect_stdout(io.StringIO()):
        calibrate(root, a.seed)
    freeze(root)
    if a.challenge:
        challenge.prepare(root / "challenge")
    build(root)
    watch = subprocess.Popen(
        [sys.executable, "-m", "material_bench.publish", str(root), "--watch"]
    )
    try:
        show()
        batch(root, a.workers, a.seed)
        if a.challenge:
            challenge.batch(root / "challenge")
    finally:
        if watch.poll() is None:
            watch.terminate()
        watch.wait()
        build(root)
    audit(root)


if __name__ == "__main__":
    run()
