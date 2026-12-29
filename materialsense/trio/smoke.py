"""Local response simulation for protocol testing only."""

import tempfile
from pathlib import Path

from kimi_trial.offline_test import fixture
from kimi_trial.run import execute, simulator, trial

from .plan import MODELS, PINS


def test(fam):
    model, effort, _ = MODELS[fam]

    def fake(body):
        assert body["model"] == model and body["reasoning"]["effort"] == effort
        for line in reply(body):
            yield line.replace("kimi-k3.1-pro", model)

    with tempfile.TemporaryDirectory() as tmp, simulator() as rig:
        t = trial(Path(tmp), "L1", "D3-01", 1, rig)
        t.engine = MODELS[fam]
        t.protocol_path = PINS
        reply = fixture("L1", "D3-01")
        try:
            execute(t, fake)
        except Exception as e:
            print(fam, type(e).__name__, getattr(t, "issue", None), str(e)[:140])
            raise
        print(fam, t.status, t.runtime["effort"], len(t.runtime["requests"]))


if __name__ == "__main__":
    test("deepseek")
    test("kimi")
