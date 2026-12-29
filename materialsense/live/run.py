"""Run one live Codex-controlled trial or a separate hidden equipment check."""

import argparse
import os
import queue
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from live.bridge import Bridge
from live.match import Trial, write_json
from live.policy import run_policy
from live.view import FPS, View

ROOT = Path(__file__).resolve().parents[1]


def play(trial, view):
    bridge = trial.bridge
    finished = threading.Event()
    failures = []

    def worker():
        try:
            run_policy(trial, dry=view.dry)
        except Exception as exc:  # noqa: BLE001 - deliver exceptions on the UI thread
            failures.append(exc)
        finally:
            finished.set()

    t = threading.Thread(target=worker, name="robot-policy", daemon=True)
    t.start()
    view.render()
    while not finished.is_set():
        view.poll()
        try:
            event, data, future = bridge.requests.get(timeout=0.08)
        except queue.Empty:
            view.render()
            continue
        result = None
        try:
            if event == "ready":
                view.stage = "start"
                if not view.dry:
                    import glfw

                    glfw.focus_window(view.win)
                    for countdown in range(7, 0, -1):
                        view.seconds = countdown
                        view.hold(0.9)
                view.stage = "think"
            elif event == "motion":
                result = view.motion(*data)
            elif event == "reading":
                view.measurements.append(data)
                view.active = ""
                view.stage = "think"
                view.draw_cameras()
                view.hold(0.5)
            elif event == "sealed":
                view.stage = "sealed"
                view.current = data
                view.decisions.append(data)
                view.active = ""
            elif event == "audit":
                view.stage = "audit"
            view.render()
        except BaseException as exc:
            future.set_exception(exc)
            raise
        future.set_result(result)
    t.join()
    if failures:
        raise failures[0]
    if trial.result is None:
        raise RuntimeError("No official verdict")
    view.stage = "done"
    view.hold(4.2)
    view.last_img.save(trial.path / "finish.png")


def run(folder, dry):
    bridge = Bridge()
    trial = Trial(folder, bridge)
    view = View(trial, dry=dry)
    try:
        trial.begin()
        view.open_movie()
        play(trial, view)
    except BaseException as exc:
        bridge.cancelled.set()
        if folder.exists():
            trial.record("error", error=type(exc).__name__)
        if not isinstance(exc, InterruptedError):
            view.stage = "failed"
            view.hold(1)
        raise
    finally:
        bridge.cancelled.set()
        view.close()
    if dry:
        assert trial.result["correct"] and trial.result["spent"] == 14
    write_json(
        folder / "run.json",
        {
            "mode": "scripted_selftest" if dry else "live_codex",
            "runtime": trial.runtime,
            "actions": trial.ledger,
            "submission": trial.submission,
            "verdict": trial.result,
            "video_duration_s": view.frame_count / FPS,
            "answer": trial.message,
        },
    )
    if not dry:
        from live.review import make_review

        make_review(folder)
        from live.verify import audit

        audit(folder)
    print("Saved", str(folder), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--check-dir", type=Path)
    parser.add_argument("--open-review", action="store_true")
    opts = parser.parse_args()
    os.umask(0o077)
    if opts.self_test:
        with tempfile.TemporaryDirectory(prefix="inspection-check-") as d:
            run(opts.check_dir or Path(d) / "test", True)
    else:
        if opts.check_dir:
            parser.error("--check-dir is only for a self-test")
        folder = ROOT / "output" / "live" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        print("Run", str(folder), flush=True)
        run(folder, False)
        if opts.open_review:
            import subprocess

            subprocess.run(["/usr/bin/open", str(folder / "review.html")], check=False)


if __name__ == "__main__":
    main()
