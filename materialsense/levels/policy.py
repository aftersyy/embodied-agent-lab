"""Agent-visible data; simulator runs in a distinct process. No file or shell tool."""

from importlib import import_module

from material_bench import driver as d


class Episode(d.Trial):
    def __init__(self, root, pair, rig):
        c = pair["case"]
        self.impl = import_module("levels." + c["level"].lower())
        c["modes"] = list(self.impl.tools(c))
        super().__init__(root, pair, rig)
        self.prompt = self.impl.prompt(c)
        self.config["prompt"] = self.prompt
        self.runtime.update(level=c["level"], case=c["source_id"])
        self.save()

    def call(self, name, **args):
        if name in {"observe", "submit"} or self.submission:
            return super().call(name, **args)
        step = self.steps[-1]
        requested = self.impl.price(name, args)
        if requested > self.left:
            return dict(status="over_budget", remaining=self.left)
        n = len(self.steps)
        data = self.robot(
            "motion",
            index=n,
            tool=name,
            args={k: v for k, v in args.items() if k not in ("basis", "intent")},
        )
        obs = data["obs"]
        if data["media"]:
            step.update(
                video=f"{n:02}.mp4",
                csv=f"{n:02}.csv",
                jpg=f"{n:02}.jpg",
                series=data["series"],
            )
            step["image_digest"] = d.digest(self.path / step["jpg"])
        if obs["status"] in {"measured", "out_of_spec"}:
            step["cost"] = requested
            self.left -= requested
            if obs.get("mode") == "slide" and obs["status"] == "measured":
                self.nslide += 1
                if self.nslide == self.case.get("drop_at"):
                    obs["tangent_N"] = None
                    obs["status"] = "missing_tangent"
        obs["remaining"] = self.left
        if "mode" in obs:
            self.history.append(
                {k: v for k, v in obs.items() if k not in {"state", "profile"}}
            )
        return obs


def configure(level):
    return Episode
