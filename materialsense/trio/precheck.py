"""Check sealed attempts in their own directories without any comparison or model access."""

import os
import time
import traceback

from .audit import cached, paths
from .plan import OUTPUT


def monitor():
    os.umask(0o077)
    examined = set()
    errors = []
    while True:
        pending = []
        finished = True
        for family in ["deepseek", "kimi"]:
            root = OUTPUT / family
            if not (root / "COMPLETE").exists():
                finished = False
            for p in paths(family):
                if p in examined:
                    continue
                pending.append((family, p))
        for task in pending:
            try:
                cached(task)
            except Exception as exc:  # noqa: BLE001 -- report interrupted checker jobs
                errors.append(
                    (
                        task[0],
                        task[1].parts[-3:],
                        type(exc).__name__,
                        traceback.extract_tb(exc.__traceback__)[-1].lineno,
                    )
                )
                print("audit error", errors[-1], flush=True)
            examined.add(task[1])
        if pending:
            print(
                "Verified",
                len(examined) - len(errors),
                "errors",
                len(errors),
                flush=True,
            )
        if finished or (OUTPUT / "end-precheck").exists():
            break
        time.sleep(8)


if __name__ == "__main__":
    monitor()
