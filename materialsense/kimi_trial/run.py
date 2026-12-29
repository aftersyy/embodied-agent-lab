"""Three matched cases x three control interfaces. Original artifacts are read-only."""

import errno
import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from materials_v2 import run
from materials_v2.judge import assess
from materials_v2.run import d

from .client import MODEL, Failure, KimiClient, provider, relay
from .connect import OUT, ROOT
from .neutral import CASES, LEVELS, session_config


def log(*x):
    print(*x, flush=True)


@contextmanager
def simulator():
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("MOONSHOT_API_KEY", "KIMI_API_KEY", "OPENAI_API_KEY")
    }
    with subprocess.Popen(
        [sys.executable, "-m", "materials_v2.motion"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    ) as rig:
        try:
            yield rig
        finally:
            rig.stdin.close()


def execute(t, send):
    t.robot("setup", case=t.case)
    t.config.update(board="board.jpg", board_digest=d.digest(t.path / "board.jpg"))
    adapter = d.integrations.load_integration("v2_adapter")
    adapter.active_trial = t
    cfg = session_config(t)
    try:
        return _execute(t, send, cfg)
    finally:
        adapter.active_trial = None


@contextmanager
def isolated_directory():
    """The macOS profile cleaner can race deletion of a temporary subdirectory."""
    folder = tempfile.mkdtemp(prefix="mskimi-")
    try:
        yield folder
    finally:
        for delay in (0, 0.05, 0.2, 0.5, 1):
            time.sleep(delay)
            try:
                shutil.rmtree(folder)
                break
            except OSError as err:
                if not os.path.exists(folder):
                    break
                if (
                    err.errno not in (errno.ENOTEMPTY, errno.EBUSY, errno.ENOENT)
                    or delay == 1
                ):
                    raise


def _execute(t, send, cfg):
    with d.Session(cfg) as session:
        with (
            isolated_directory() as w,
            relay(t, send) as (port, token),
        ):
            client = KimiClient(t, w, port, token)
            try:
                client.start(session.tools)
                client.play()
            finally:
                client.close()
        result = session.finish()
        if (
            t.result != assess(t.case, t.steps)
            or result.task_success != t.result["correct"]
        ):
            raise Failure("判定不一致")
    tokens = t.runtime["tokens"]
    if (
        tokens["totalTokens"] != tokens["inputTokens"] + tokens["outputTokens"]
        or tokens["totalTokens"] <= 0
    ):
        raise Failure("用量核验失败")
    t.status = "done"
    t.save()


def trial(root, level, key, k, rig):
    folder = root / level / key
    folder.mkdir(parents=True, exist_ok=True)
    return run.Episode(folder, run.make()[key], level, k, rig)


def run_all(url, model, key):
    if model != MODEL:
        raise Failure("未获指定型号")
    send = provider(url, key)
    root = OUT / "raw"
    root.mkdir(exist_ok=True, parents=True)
    with (OUT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with simulator() as rig:
            for case in CASES:
                for level in LEVELS:
                    path = root / level / case
                    for attempt in range(1, 4):
                        p = path / str(attempt)
                        if p.exists():
                            trace = run.read(p / "trace.json")
                            if trace["status"] == "done":
                                if trace["runtime"]["model"] != MODEL:
                                    raise Failure("型号变化")
                                if trace["grade"]["correct"]:
                                    break
                                continue
                            backup = OUT / "interrupted" / level / case
                            backup.mkdir(exist_ok=True, parents=True)
                            p.rename(backup / str(time.time_ns()))
                        t = trial(root, level, case, attempt, rig)
                        log("开始", level, case, attempt)
                        try:
                            execute(t, send)
                        except Exception as exc:
                            t.status = "error"
                            reason = getattr(t, "issue", None) or (
                                str(exc)
                                if isinstance(exc, Failure)
                                else type(exc).__name__
                            )
                            t.record("infrastructure", reason=reason)
                            t.save()
                            log("暂停", reason)
                            raise
                        log(
                            level,
                            case,
                            attempt,
                            t.result["correct"],
                            len(t.steps),
                            t.runtime["tokens"]["totalTokens"],
                            t.elapsed(),
                        )
                        if t.result["correct"]:
                            break
    log("9 组完成")
    if Path(__file__).with_name("compare.py").is_file():
        safe_env = {
            k: os.environ[k]
            for k in ["HOME", "PATH", "LANG", "TMPDIR"]
            if k in os.environ
        }
        subprocess.run(
            [sys.executable, "-m", "kimi_trial.compare"],
            env=safe_env,
            cwd=ROOT,
            check=True,
        )
        subprocess.run(["open", str(OUT / "index.html")], check=False)


def start(url, model, key):
    return run_all(url, model, key)
