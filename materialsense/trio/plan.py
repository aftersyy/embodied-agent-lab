"""Frozen source for all 40 main tasks. No completed run is read here."""

import json
from pathlib import Path

from kimi_trial import neutral
from materials_v2 import run

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output/benchmark/trio-full"
PINS = Path(__file__).with_name("public-v2.json")
CASES = tuple(run.make())
LEVELS = tuple(run.LEVELS)
TASKS = [(level, case) for case in CASES for level in LEVELS]
assert len(TASKS) == 120 and {x[:2] for x in CASES} == {
    "D" + str(i) for i in range(1, 8)
}
MODELS = {
    "kimi": ("kimi-k3.1-pro", "high", "moonshot"),
    "deepseek": ("deepseek-flash", "max", "deepseek"),
    "astra": ("gpt-6.3-astra", "high", "openai"),
}
NAMES = {
    "kimi": "Kimi K3.1 Pro High",
    "deepseek": "DeepSeek V4.1 Flash 1214 Max",
    "astra": "GPT-6.3 Astra High",
}
HOSTS = {
    "cn": "https://api.moonshot.cn/v1",
    "ai": "https://api.moonshot.ai/v1",
    "ds": "https://api.deepseek.com",
}


def plan():
    return {
        "cases": CASES,
        "levels": LEVELS,
        "models": MODELS,
        "max_attempts": 3,
        "max_calls": 20,
        "stop": "first_success",
        "controls": "Codex + uni-robot-agent + MuJoCo",
        "protocol_sha256": run.d.digest(PINS),
        "rubric_sha256": run.d.digest(ROOT / "process_score/score.py"),
        "score": "D1-D7 macro, L1-L3 macro. Pool fastest and fewest tokens per item across nine successful arms, including retries. T5 excluded.",
    }


if __name__ == "__main__":
    neutral.CASES = CASES
    pins = neutral.make_protocol()
    assert len(pins) == 120
    if PINS.exists():
        assert pins == run.read(PINS)
    else:
        with PINS.open("x") as f:
            json.dump(pins, f, indent=2, sort_keys=True)
    snapshot = OUTPUT / "plan.json"
    data = json.dumps(plan(), ensure_ascii=False, indent=2)
    if snapshot.exists():
        assert snapshot.read_text() == data
    else:
        snapshot.write_text(data)
    print("FROZEN", len(pins))
