"""Exercise the local Codex/uni-robot/physics protocol with fixture actions. Never sends API traffic."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .client import MODEL
from .neutral import CASES, LEVELS, digest
from .run import OUT, execute, run, simulator, trial

BASE = OUT / "raw"


def fixture(level, key, k=1):
    tr = run.read(BASE / level / key / str(k) / "trace.json")
    steps = iter(tr["steps"])

    def respond(body):
        item = next(steps, None)
        obj = {
            "id": "resp_fixture",
            "model": MODEL,
            "status": "in_progress",
            "output": [],
        }

        def event(name, **extra):
            yield "event: " + name
            yield "data: " + json.dumps(dict(type=name, **extra))
            yield ""

        yield from event("response.created", response=obj)
        if item:
            out = {
                "type": "function_call",
                "id": "fc_" + item["id"],
                "call_id": item["id"],
                "name": item["tool"],
                "arguments": json.dumps(item["args"], ensure_ascii=False),
                "status": "completed",
            }
        else:
            out = {
                "type": "message",
                "role": "assistant",
                "id": "msg_1",
                "status": "completed",
                "content": [{"type": "output_text", "text": "fixture"}],
            }
        yield from event("response.output_item.added", item=out, output_index=0)
        yield from event("response.output_item.done", item=out, output_index=0)
        obj.update(
            output=[out],
            status="completed",
            usage={
                "input_tokens": 22,
                "output_tokens": 2,
                "total_tokens": 24,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens_details": {"reasoning_tokens": 0},
            },
        )
        yield from event("response.completed", response=obj)

    return respond


def test(level="L1", key="D3-01", k=1, verbose=False):
    with tempfile.TemporaryDirectory() as folder, simulator() as rig:
        t = trial(Path(folder), level, key, k, rig)
        if verbose:

            def debug(p):
                print(
                    [
                        str(x.get("content"))[:350]
                        for x in p["input"]
                        if x.get("role") == "developer"
                    ],
                    flush=True,
                )
                print(
                    "shape",
                    list(p),
                    [x.get("name") for x in p["tools"]],
                    [(x.get("type"), x.get("role")) for x in p["input"]],
                    p.get("reasoning"),
                    flush=True,
                )

            t.debug = debug
        respond = fixture(level, key, k)
        sent = []

        def fake_endpoint(body):
            sent.append(digest(body))
            yield from respond(body)

        try:
            execute(t, fake_endpoint)
        except Exception:
            print("Issue", getattr(t, "issue", None), flush=True)
            raise
        orig = run.read(BASE / level / key / str(k) / "trace.json")
        assert [s["reply"] for s in t.steps] == [s["reply"] for s in orig["steps"]]
        assert t.result == orig["grade"]
        receipts = [
            json.loads(line)
            for line in (t.path / "context-checks.jsonl").read_text().splitlines()
        ]
        assert len(sent) == len(t.steps) + 1
        assert [r["body_sha256"] for r in receipts] == sent
        assert [r["own_steps"] for r in receipts] == list(range(len(sent)))
        assert all(
            r["accepted"] and r["thread_sha256"] == t.runtime["thread_sha256"]
            for r in receipts
        )
        print("Validated local recorded actions", level, key, k, len(t.steps))
        return len(sent)


def suite():
    forbidden = (run.DEFAULT.resolve(), (OUT.parent / "v2-process-scores").resolve())
    reads = []

    def guard(event, args):
        if event == "open" and isinstance(args[0], (str, bytes)):
            path = Path(
                args[0].decode() if isinstance(args[0], bytes) else args[0]
            ).resolve()
            if any(path.is_relative_to(root) for root in forbidden):
                reads.append(path)
                raise AssertionError("Provider archive accessed during isolated test")

    # This command runs in a throwaway interpreter. Audit just this Python process.
    sys.addaudithook(guard)
    count = sum(test(level, key) for key in CASES for level in LEVELS)
    assert not reads
    print("Verified offline request checks:", count, "Astra archive opens:", len(reads))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true")
    if parser.parse_args().all:
        suite()
    else:
        test(verbose=True)
