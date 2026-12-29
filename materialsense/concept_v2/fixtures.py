"""Isolated MuJoCo fixture checks for a proposed benchmark. No model inference."""

import csv
import json
from pathlib import Path

import mujoco as mj
import numpy as np

BASE = Path(__file__).parent


def fixture(body, gravity=0, dt=0.0005):
    m = mj.MjModel.from_xml_string(f"""<mujoco>
    <option gravity="0 0 {gravity}" timestep="{dt}" integrator="implicitfast"/>
    <default><geom solref=".0016 1" solimp=".96 .99 .0002" friction=".20 .002 .0001" condim="3"/></default>
    <worldbody>{body}</worldbody></mujoco>""")
    return m, mj.MjData(m)


def axial(mass=None, soft=None, force=None):
    weigh = mass is not None
    k = 750 if weigh else 1000
    damp = 32 if weigh else 12
    payload = mass / 1000 if weigh else 0.035
    m, d = fixture(
        f"""<body>
      <joint type="slide" axis="0 0 -1" stiffness="{k}" damping="{damp}"/>
      <geom type="box" size=".01 .01 .01" mass="{payload}"/>
    </body>""",
        -9.81 if weigh else 0,
    )
    points = []
    for i in range(1200):
        if not weigh:
            # Shared compliant cap; the backing engages after 1.2 mm.
            d.qfrc_applied[0] = force * min(i / 200, 1) - (500 if soft else 9000) * max(
                0, d.qpos[0] - 0.0012
            )
        mj.mj_step(m, d)
        if i % 10 == 9:
            reading = k * d.qpos[0] / 9.81 * 1000 if weigh else d.qpos[0] * 1000
            points.append([round(d.time, 4), round(float(reading), 5)])
    result = round(float(np.mean([p[1] for p in points[-10:]])), 1 if weigh else 3)
    return points, result


def scan(pitch, along=False):
    ribs = "".join(
        f'<geom type="capsule" size=".0006" fromto="{i / 1000} -.03 0 {i / 1000} .03 0"/>'
        for i in range(-24, 25, pitch)
    )
    m, d = fixture(
        f"""<geom type="box" pos="0 0 -.002" size=".030 .031 .002"/>{ribs}
    <body pos="0 0 .002">
       <joint type="slide" axis="{"0 1 0" if along else "1 0 0"}"/>
       <joint type="slide" axis="0 0 1" damping="2"/>
       <geom type="sphere" size=".002" mass=".012"/>
    </body>""",
        dt=0.00025,
    )
    d.qpos[1] = 0.0009
    points = []
    for i in range(-800, 6001):
        d.qpos[0] = -0.0195 + max(0, i) * 0.000006
        d.qvel[0] = 0.024 if i >= 0 else 0
        d.qfrc_applied[1] = -1
        mj.mj_step(m, d)
        if i >= 0 and i % 10 == 0:
            points.append([round(i * 0.00025, 5), round(float(d.qpos[1]) * 1000, 5)])
    z = np.asarray(points)[:, 1]
    # Estimate pitch from successive upward crossings of a fixed height.
    events = np.where((z[:-1] < 0.4) & (z[1:] >= 0.4))[0]
    gap = (
        round(float(np.median(np.diff(events)) * 0.06), 1) if len(events) > 1 else None
    )
    return points, gap


def main():
    signals = {}
    for mass in [110, 140, 180, 230, 250, 460]:
        signals[f"w{mass}"] = axial(mass=mass)
        assert abs(signals[f"w{mass}"][1] - mass) < 0.5
    for kind, force in [("light", 0.6), ("deep", 2.4)]:
        for soft in [True, False]:
            signals[kind + str(int(soft))] = axial(soft=soft, force=force)
    for p in [3, 6]:
        for along in [True, False]:
            name = ("along" if along else "cross") + str(p)
            signals[name] = scan(p, along)
    with (BASE / "fixture_traces.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["fixture", "time_s", "value", "unit"])
        for k, (pts, v) in signals.items():
            w.writerows((k, t, a, "g" if k.startswith("w") else "mm") for t, a in pts)
            print(k, v, min(x[1] for x in pts), max(x[1] for x in pts))
    assert signals["along3"] == signals["along6"]
    assert signals["light0"] == signals["light1"]
    assert [signals[f"cross{p}"][1] for p in (3, 6)] == [3, 6]
    assert signals["deep0"][1] < 1.6 < signals["deep1"][1]
    (BASE / "readings.json").write_text(
        json.dumps(
            {k: dict(data=x, value=v) for k, (x, v) in signals.items()},
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
