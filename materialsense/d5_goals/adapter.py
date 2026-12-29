"""Additive, opt-in factory for existing isolated Codex / uni-robot-agent runners."""

from pathlib import Path

from materials_v2 import run

from . import calibrate_reading, prompt


class GoalEpisode(run.Episode):
    def save(self):
        # Parent calls save before opening a client. Replace the legacy instructions before
        # first persistence, including the exact prompt field used by the transport.
        self.config["prompt"] = self.prompt = prompt(self.case, self.level)
        super().save()

    def call(self, name, **args):
        obs = super().call(name, **args)
        if name in ("probe", "drive") and obs.get("mode") == "press":
            calibrate_reading(obs)
            if self.history:
                self.history[-1].update(
                    {
                        k: obs[k]
                        for k in (
                            "reference_depth_mm",
                            "tolerance_mm",
                            "instrument_status",
                        )
                        if k in obs
                    }
                )
        return obs


def episode(root, c, level, rig):
    folder = root / level / c["source_id"]
    folder.mkdir(parents=True, exist_ok=True)
    t = GoalEpisode(folder, c, level, 1, rig)
    t.protocol_path = Path(__file__).with_name("protocol.json")
    return t
