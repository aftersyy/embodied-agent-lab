"""Fresh local Codex CLI context and a private stdio MCP simulator for one trial."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from .game import ARGS, TASK, new_order

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "blind"
PROMPT = (
    "你在参加一次仿真触觉测试。先调用 tactile 的 observe 获取实验规则，然后根据测量结果自主安排触探。"
    "每次只选择一个动作，不并行。禁止访问任何外部信息。"
    + TASK
    + "调用 submit 一次，再用中文列出关键测量证据和花费，不要声称知道判分结果。"
)


def case_path(tag):
    if tag is None:
        return None
    if not re.fullmatch("[a-zA-Z0-9_-]{1,50}", tag):
        raise ValueError("Case names must be simple private identifiers")
    cases = OUT / "private-cases"
    cases.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = cases / (tag + ".json")
    try:
        with path.open("x") as f:
            json.dump(new_order(), f)
    except FileExistsError:
        pass
    return path


def settings(run, case):
    args = ["-m", "agent.server", "--run", str(run)]
    if case:
        args += ["--case", str(case)]
    return f"""default_permissions = "tactile"
approval_policy = "never"
web_search = "disabled"
[features]
shell_tool = false
unified_exec = false
view_image = false
image_generation = false
apps = false
plugins = false
hooks = false
browser_use = false
computer_use = false
memories = false
multi_agent_v2 = false
[permissions.tactile.filesystem]
":minimal" = "read"
":workspace_roots" = "read"
[permissions.tactile.network]
enabled = false
[mcp_servers.tactile]
command = {json.dumps(sys.executable, ensure_ascii=False)}
args = {json.dumps(args, ensure_ascii=False)}
cwd = {json.dumps(str(ROOT), ensure_ascii=False)}
required = true
startup_timeout_sec = 30
tool_timeout_sec = 30
enabled_tools = {json.dumps(list(ARGS))}
default_tools_approval_mode = "auto"
"""


def setup(tmp, run, case):
    home = tmp / "home"
    home.mkdir()
    runtime = home / "codex"
    runtime.mkdir()
    work = tmp / "participant"
    work.mkdir()
    (runtime / "config.toml").write_text(settings(run, case))
    (work / "task.txt").write_text(PROMPT)
    scratch = tmp / "scratch"
    scratch.mkdir()
    env = {
        "HOME": str(home),
        "CODEX_HOME": str(runtime),
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "en_US.UTF-8",
        "TMPDIR": str(scratch),
    }
    return work, env


def preflight(exe, work, env):
    def run(*args):
        return subprocess.run(
            [exe, *args],
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

    listing = run("mcp", "list", "--json")
    if listing.returncode:
        raise RuntimeError(listing.stderr[:500])
    servers = json.loads(listing.stdout)
    if [s["name"] for s in servers if s["enabled"]] != ["tactile"]:
        raise RuntimeError("Unexpected MCP configuration")
    if sys.platform != "darwin":
        raise RuntimeError("Local preflight currently targets macOS")
    # Positive and negative controls. No protected content is printed or forwarded.
    prefix = ["sandbox", "-P", "tactile", "-C", str(work), "--", "/bin/cat"]
    public = run(*prefix, str(work / "task.txt"))
    if public.returncode or public.stdout != PROMPT:
        raise RuntimeError("Positive control failed: sandbox did not read public task")
    protected = [
        ROOT / "bench.xml",
        ROOT / "build_scene.py",
        ROOT / "agent/game.py",
        Path(env["CODEX_HOME"]) / "config.toml",
    ]
    if (ROOT / "output" / "validation-full.csv").exists():
        protected.append(ROOT / "output" / "validation-full.csv")
    probe = work.parent / "private-grading-canary"
    probe.write_text("private")
    protected.append(probe)
    for p in protected:
        p.stat()
        check = run(*prefix, str(p))
        if (
            not check.returncode
            or check.stdout
            or not any(
                msg in check.stderr
                for msg in ["Operation not permitted", "Permission denied"]
            )
        ):
            raise RuntimeError(f"Sandbox check failed for {p.name}")
    print(
        "Codex CLI preflight OK. Public task readable. Private reads denied:",
        len(protected),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--case", help="private case identifier, reuse across models for paired layouts"
    )
    parser.add_argument("--model", help="explicit model ID for a live run")
    parser.add_argument(
        "--live",
        action="store_true",
        help="run Codex with CODEX_API_KEY, may incur costs",
    )
    args = parser.parse_args()
    if args.live and (not args.model or not os.getenv("CODEX_API_KEY")):
        parser.error(
            "Live CLI requires --model and CODEX_API_KEY. No credential is needed for preflight."
        )
    exe = shutil.which("codex")
    if not exe:
        parser.error("Codex CLI is not installed")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(
        prefix="tactile-observer-", dir=Path.home() / "Library/Caches"
    ) as base:
        tmp = Path(base).resolve()
        run = (
            OUT / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            if args.live
            else tmp / "test-run"
        )
        case = case_path(args.case) if args.live else None
        work, env = setup(tmp, run, case)
        preflight(exe, work, env)
        if not args.live:
            return
        env["CODEX_API_KEY"] = os.environ["CODEX_API_KEY"]
        # Do not use --sandbox read-only here: it overrides the restricted named profile.
        cmd = [
            exe,
            "exec",
            "--strict-config",
            "--ephemeral",
            "--skip-git-repo-check",
            "--no-read-memories",
            "--no-subagents",
            "--web-search",
            "disabled",
            "--model",
            args.model,
            "-",
        ]
        done = subprocess.run(
            cmd,
            cwd=work,
            env=env,
            input=PROMPT,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if done.returncode or not (run / "grade.json").is_file():
            raise SystemExit(
                "No sealed trial. Check API access, model ID and CLI compatibility. No score recorded by runner."
            )
        (run / "response.txt").write_text(done.stdout)
        (run / "model.json").write_text(
            json.dumps({"model": args.model, "case": args.case})
        )
        print("Sealed result in", run)


if __name__ == "__main__":
    main()
