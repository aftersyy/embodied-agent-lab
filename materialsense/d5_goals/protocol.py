"""Freeze goal-only prompts, board image and tools for the existing isolated runners."""

import json
import tempfile
from pathlib import Path

from kimi_trial.neutral import config_hashes, dynamic_tools, session_config
from kimi_trial.run import simulator
from materials_v2.run import d

from . import LEVELS, bank
from .adapter import episode

PINS = Path(__file__).with_name("protocol.json")


def build():
    out = {}
    adapter = d.integrations.load_integration("v2_adapter")
    tools = {}
    with tempfile.TemporaryDirectory() as data, simulator() as rig:
        for key, c in bank().items():
            for level in LEVELS:
                t = episode(Path(data), c, level, rig)
                if level == LEVELS[0]:
                    t.robot("setup", case=t.case)
                    board = d.digest(t.path / "board.jpg")
                adapter.active_trial = t
                try:
                    with d.Session(session_config(t)) as session:
                        t.config.update(
                            board="board.jpg",
                            board_digest=board,
                            tools=dynamic_tools(session.tools),
                        )
                        session.finish()
                finally:
                    adapter.active_trial = None
                assert tools.setdefault(level, t.config["tools"]) == t.config["tools"]
                out[level + "/" + key] = config_hashes(t.config)
    assert len({v["board"] for v in out.values()}) == 1, "Initial appearance differs"
    return out


if __name__ == "__main__":
    pins = build()
    if PINS.exists():
        if json.loads(PINS.read_text()) != pins:
            raise ValueError("Public protocol drifted. Create a separate version.")
    else:
        PINS.write_text(json.dumps(pins, sort_keys=True, indent=2) + "\n")
    print(len(pins), "public configurations; same starting image; no model calls.")
