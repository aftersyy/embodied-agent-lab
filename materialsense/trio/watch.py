"""Supervise only the current authorized benchmark, without access to keys."""

import argparse
import fcntl
import os
import subprocess
import sys
import time

from .plan import OUTPUT, ROOT
from .progress import save


def active(root):
    path = root / "lock"
    if not path.is_file():
        return False
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def focus_prompt():
    for folder in ["kimi", "deepseek"]:
        path = OUTPUT / folder / "dialog.pid"
        if not path.exists() or not active(path.parent):
            continue
        try:
            pid = int(path.read_text())
        except (FileNotFoundError, ValueError):
            continue
        proc = subprocess.run(
            ["/bin/ps", "-p", str(pid), "-o", "comm="],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.stdout.strip() != "/usr/bin/osascript":
            continue
        js = f'ObjC.import("AppKit"); $.NSRunningApplication.runningApplicationWithProcessIdentifier({pid}).activateWithOptions(3)'
        subprocess.run(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", js],
            stdout=subprocess.DEVNULL,
            check=False,
        )
        return True
    return False


def queue(root, count):
    tmp = root / "pending-size"
    tmp.write_text(str(count))
    tmp.replace(root / "dispatch")


def refresh():
    for family in ["astra", "kimi", "deepseek"]:
        if family != "astra" and not (OUTPUT / family / "COMPLETE").is_file():
            continue
        if (OUTPUT / ("evidence-" + family + ".json")).is_file():
            continue
        subprocess.run(
            [sys.executable, "-m", "trio.audit", family], cwd=ROOT, check=True
        )
    subprocess.run([sys.executable, "-m", "trio.compare"], cwd=ROOT, check=True)
    subprocess.run(["/usr/bin/python3", "-m", "trio.ui_test"], cwd=ROOT, check=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--attach", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    args = parser.parse_args()
    if args.refresh:
        refresh()
        return
    with (OUTPUT / ".monitor.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("已有监控进程。")
            focus_prompt()
            return
        families = ["kimi", "deepseek"]
        roots = [OUTPUT / f for f in families]
        env = {
            k: os.environ[k]
            for k in ["HOME", "PATH", "LANG", "TMPDIR"]
            if k in os.environ
        }
        dispatch = set()
        expanded = set()
        previous = {}
        live = None
        if not args.attach:
            for r in roots:
                if not active(r):
                    (r / "STOP").unlink(missing_ok=True)
                    (r / "PAUSE").unlink(missing_ok=True)
            live = subprocess.Popen(
                [sys.executable, "-u", "-m", "trio.launch", "--staged"],
                cwd=ROOT,
                env=env,
            )
        idle = 0
        started = time.time()
        while True:
            save()
            running = False
            for r in roots:
                if (r / "COMPLETE").is_file():
                    continue
                if not active(r):
                    continue
                running = True
                n = sum(1 for _ in (r / "tasks").glob("*.ok"))
                if previous.get(r) != n:
                    print(r.name, n, "/ 120", flush=True)
                    previous[r] = n
                workers = list(r.glob("worker-*.log"))
                if r not in dispatch:
                    time.sleep(0.2)
                    if (
                        not any(z.stat().st_mtime > started for z in workers)
                        and not (r / "dispatch").exists()
                    ):
                        queue(r, 1)
                    dispatch.add(r)
                if (
                    r not in expanded
                    and n > 0
                    and any(
                        "DONE " in z.read_text()
                        for z in workers
                        if z.stat().st_mtime >= started
                    )
                ):
                    if args.workers > 1:
                        queue(r, args.workers - 1)
                    expanded.add(r)
                    print(r.name, "已通过首组检查，正在执行剩余题目", flush=True)
                if r not in expanded and any(
                    "HOLD " in z.read_text()
                    for z in workers
                    if z.stat().st_mtime >= started
                ):
                    (r / "STOP").touch()
            if all((r / "COMPLETE").exists() for r in roots):
                break
            if not running and (not live or live.poll() is not None):
                idle += 1
                if idle >= 4:
                    break
            else:
                idle = 0
            if (
                not args.attach
                and live
                and live.poll() is None
                and any((r / "COMPLETE").exists() for r in roots)
                and all((r / "COMPLETE").exists() or not active(r) for r in roots)
            ):
                break
            time.sleep(4)
        if live:
            live.wait()
        save()
        if any((r / "COMPLETE").exists() for r in roots):
            refresh()
            print("核验与导出完成", OUTPUT / "index.html", flush=True)
            if not args.attach:
                subprocess.run(["open", str(OUTPUT / "index.html")], check=False)
        else:
            print("尚无新模型的完整结果，保留历史基线。")


if __name__ == "__main__":
    main()
