"""Independent task fingerprints. Regenerate from the original generator and renderer, never a model run."""

import hashlib
import json
import tempfile
from pathlib import Path

from materials_v2 import run
from materials_v2.run import d

PINS = Path(__file__).with_name("protocol_v2.json")
CASES = ("D3-01", "D2-03", "D7-03")
LEVELS = ("L1", "L2", "L3")


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def config_hashes(config):
    return {k: digest(config[k]) for k in ["base", "developer", "prompt", "tools"]} | {
        "board": config["board_digest"]
    }


def dynamic_tools(tools):
    return [
        {
            "type": "function",
            "name": s["name"],
            "description": s["description"],
            "inputSchema": s["input_schema"],
            "deferLoading": False,
        }
        for s in tools.list()
    ]


def session_config(t):
    return d.SessionConfig(
        integration="v2_adapter",
        instruction=t.prompt,
        output_dir=t.path / "uni",
        env_url="http://in-process.invalid",
        no_sam3=True,
        tool_return_mode="immediate",
        resource_scheduling="global-serial",
        telemetry="off",
    )


def make_protocol():
    from .run import simulator

    bank = run.make()
    adapter = d.integrations.load_integration("v2_adapter")
    result = {}
    with (
        tempfile.TemporaryDirectory(prefix="neutral-ms-") as folder,
        simulator() as rig,
    ):
        for case in CASES:
            for level in LEVELS:
                target = Path(folder) / level / case
                target.mkdir(parents=True)
                t = run.Episode(target, bank[case], level, 1, rig)
                t.robot("setup", case=t.case)
                adapter.active_trial = t
                try:
                    with d.Session(session_config(t)) as session:
                        t.config.update(
                            board="board.jpg",
                            board_digest=d.digest(t.path / "board.jpg"),
                            tools=dynamic_tools(session.tools),
                        )
                        result[f"{level}/{case}"] = config_hashes(t.config)
                        session.finish()
                finally:
                    adapter.active_trial = None
    return result


if __name__ == "__main__":
    neutral = make_protocol()
    if PINS.exists():
        if run.read(PINS) != neutral:
            raise RuntimeError("Neutral protocol changed")
        print("Pinned neutral contexts verified:", len(neutral))
    else:
        with PINS.open("x") as output:
            json.dump(neutral, output, indent=2, sort_keys=True)
        print("Pinned neutral contexts from scene generator:", len(neutral))
