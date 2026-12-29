"""Operator console, one MCP action per line. No external inference request."""

import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from .codex_run import ROOT, preflight, setup
from .demo import Harness
from .game import store


def main():
    os.umask(0o077)
    exe = shutil.which("codex")
    with tempfile.TemporaryDirectory(
        prefix="tactile-console-", dir=Path.home() / "Library/Caches"
    ) as t:
        tmp = Path(t).resolve()
        private = tmp / "trial"
        work, env = setup(tmp, private, None)
        preflight(exe, work, env)
        client = Harness(exe, work, env)
        trace = []
        try:
            client.connect(work)
            task = client.call("observe")
            print(json.dumps(task, ensure_ascii=False), flush=True)
            print(
                "press B index 2   |   slide F thumb 1.5   |   observe   |   submit A   |   quit",
                flush=True,
            )
            while True:
                try:
                    fields = input("> ").split()
                except EOFError:
                    return
                match fields:
                    case ["observe"]:
                        response = client.call("observe")
                    case ["submit", s]:
                        response = client.call("submit", sample=s)
                    case ["press" | "slide" as tool, s, f, n]:
                        try:
                            force = float(n)
                        except ValueError:
                            print("Invalid load")
                            continue
                        if force not in task["loads_N"]:
                            print("Invalid load")
                            continue
                        response = client.call(tool, sample=s, finger=f, force_N=force)
                    case ["quit"]:
                        return
                    case _:
                        print("Invalid command")
                        continue
                trace.append(response)
                print(json.dumps(response, ensure_ascii=False), flush=True)
                if response.get("status") in (
                    "closed",
                    "call_limit",
                    "equipment_error",
                ):
                    return
                if response.get("status") == "sealed":
                    break
        finally:
            client.close()
        # Operator-only record, available after the Codex tool session is closed.
        proof = {
            "policy": "Interactive console through Codex app-server. Not a scored blind model run.",
            "task": task,
            "outputs": trace,
            "post_run_evaluation": json.loads((private / "grade.json").read_text()),
        }
        (ROOT / "output").mkdir(exist_ok=True)

        file = (
            ROOT
            / "output"
            / ("exploration-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
        )
        store(file, proof)
        print(file.name, proof["post_run_evaluation"])


if __name__ == "__main__":
    main()
