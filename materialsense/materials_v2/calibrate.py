"""Independent scripted feasibility tests. Does not call a model and never used as a policy."""

import sys

from materials_v2.judge import assess
from materials_v2.motion import Arm, act
from materials_v2.spec import LEVELS, make


def probes(c):
    f = c["family"]
    if f == "D4":
        return [("A", "mid"), ("A", "deep")]
    if f == "D5":
        first = c["pivot"]
        idx = next(
            i
            for i in range(3)
            if i != first
            and len(
                {
                    v[i]
                    for v in c["book"].values()
                    if v[first] == c["book"][c["expected"]][first]
                }
            )
            == 2
        )
        dims = "MTC"[first] + "MTC"[idx]
    else:
        dims = {"D1": "MC", "D2": c.get("dims"), "D3": "M", "D6": "MTC"}[f]
    return [
        (key, dict(M="weigh", T="scan" + s["axis"], C="deep")[col])
        for key, s in c["objects"].items()
        for col in dims
    ]


def check(c, level):
    a = Arm(c)
    steps = []

    def push(args, r=None):
        steps.append(dict(args=args, reply=act(a, level, args) if r is None else r))

    if c["family"] == "D7":
        i = c["block"] - 1
        f = [1.15, 1.72, 2.4, 3.1][i]
        if level == "L3":
            x, y = c["goal"]
            w = 24 - f / 0.76
            push(dict(path=[[0, 0, -40, 0, 42, 980]]))
            push(
                dict(
                    path=[
                        [0, 0, 0, 0, w, 750],
                        [0, 0, 30, 0, w, 1000],
                        [x, y, 0, 0, w, 1100],
                        [0, 0, -29, 0, w, 1050],
                        [0, 0, 0, 0, 42, 720],
                        [0, 0, 37, 0, 42, 940],
                    ]
                )
            )
        else:
            push(dict(skill="approach"))
            push(
                dict(skill=["gentle", "regular", "firm", "strong"][i])
                if level == "L1"
                else dict(
                    skill="carry", offset_y_mm=0, lift_mm=30, force_N=f, speed_mm_s=70
                )
            )
    else:
        if c["family"] == "D3":
            push(dict(prediction="W"), dict(status="prior_recorded"))
        for site, skill in probes(c):
            scan = skill.startswith("scan")
            mode = "scan" if scan else "weigh" if skill == "weigh" else "press"
            if level == "L1":
                push(dict(site=site, skill=skill))
            if level == "L2":
                push(
                    dict(
                        site=site,
                        mode=mode,
                        force_N=1.1
                        if scan
                        else 1
                        if mode == "weigh"
                        else 1.45
                        if skill == "mid"
                        else 2.4,
                        angle_deg=90 if skill == "scanY" else 0,
                        length_mm=36,
                        speed_mm_s=20,
                        offset_mm=0,
                        hold_ms=400,
                    )
                )
            if level == "L3":
                x, y, z = a.pose[:3]
                tx = c["objects"][site]["x"] - (18 if skill == "scanX" else 0)
                ty = -66 if mode == "weigh" else -18 if skill == "scanY" else 0
                tz = (
                    -1.2
                    if mode == "weigh"
                    else -1.65
                    if scan
                    else -1.34
                    if skill == "mid"
                    else -2
                    if c["family"] == "D4"
                    else -1.95
                )
                path = [
                    [0, 0, 12 - z, 0, 0, 400],
                    [tx - x, ty - y, 0, 0, 0, 700],
                    [0, 0, tz - 12, 0, 0, 570],
                    [0, 0, 0, 0, 0, 400],
                ]
                if scan:
                    path.append(
                        [
                            36 if skill == "scanX" else 0,
                            36 if skill == "scanY" else 0,
                            0,
                            0,
                            0,
                            1600,
                        ]
                    )
                push(dict(path=path, site=site, read=mode))
    push(dict(answer=c["expected"]), dict(status="sealed"))
    g = assess(c, steps)
    print(
        c["source_id"],
        level,
        g["correct"],
        g["reason"],
        [str(s["reply"].get("interval_mm", "")) for s in steps],
        flush=True,
    )
    if not g["correct"]:
        print(steps, flush=True)
    return g["correct"]


if __name__ == "__main__":
    checks = [
        check(c, level) for c in make().values() for level in (sys.argv[1:] or LEVELS)
    ]
    assert all(checks)
