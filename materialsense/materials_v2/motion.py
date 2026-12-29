"""Three control interfaces to the same physical scene."""

import csv
import json
import math
import sys
from pathlib import Path

import imageio_ffmpeg
import mujoco as mj
import numpy as np

from material_bench.rig import Camera
from materials_v2.physics import Arm, nums
from materials_v2.scene import X0

PRESETS = {"gentle": 1.15, "regular": 1.72, "firm": 2.4, "strong": 3.1}
FORCES = {
    "weigh": 1.0,
    "soft": 0.7,
    "mid": 1.45,
    "deep": 2.4,
    "scanX": 1.15,
    "scanY": 1.15,
}


def bad(reason):
    return dict(status="invalid", reason=reason)


def transport(a, level, args):
    # Scale is sampled before grasp, independently of later free-body motion.
    if level == "L3":
        path = args["path"]
        pos = a.pose.copy()
        targets = []
        for dx, dy, dz, dyaw, w, ms in path:
            pos[:4] += [dx, dy, dz, dyaw]
            pos[4] = w
            if not (
                abs(pos[0]) <= 115
                and abs(pos[1]) <= 85
                and -4 <= pos[2] <= 55
                and abs(pos[3]) <= 12
                and 18 <= w <= 48
                and 100 <= ms <= 2000
            ):
                return bad("位置、开口或时长越界")
            targets.append((pos.copy(), ms))
        for j, (pos, ms) in enumerate(targets):
            a.move(pos, ms, "p" + str(j + 1))
        a.hold(260)
    elif args["skill"] == "approach":
        a.move([0, 0, 0, 0, 42], 980, "align")
        a.hold(280)
    else:
        x, y = a.c["goal"]
        if level == "L1":
            f = PRESETS[args["skill"]]
            dy, h, ms = 0, 30, 1100
        else:
            f = args["force_N"]
            dy, h = args["offset_y_mm"], args["lift_mm"]
            ms = math.hypot(x, y) / args["speed_mm_s"] * 1000
        w = 24 - f / 0.76
        for p, t, phase in [
            ([0, dy, 0, 0, 42], 650, "align"),
            ([0, dy, 0, 0, w], 750, "pinch"),
            ([0, dy, h, 0, w], 1000, "lift"),
            ([x, y + dy, h, 0, w], ms, "carry"),
            ([x, y + dy, 1, 0, w], 1050, "land"),
            ([x, y + dy, 1, 0, 42], 720, "release"),
            ([x, y + dy, 38, 0, 42], 940, "clear"),
        ]:
            a.move(p, t, phase)
            a.hold(170)
        a.hold(360)
    if a.halted:
        return dict(status="safety_stop", reason=a.halted)
    d = a.d
    x, y, z = a.part()
    g = a.c["goal"]
    err = math.hypot(x - g[0], y - g[1])
    at_home = (
        np.linalg.norm(a.pose[:3]) <= 5
        and a.pose[4] >= 32
        and math.hypot(x, y) < 3
        and abs(z) < 0.5
    )
    settled = (
        abs(z) < 0.7
        and d.body("parcel").xmat[8] > 0.995
        and np.linalg.norm(d.qvel[-6:-3]) < 0.006
        and np.linalg.norm(d.qvel[-3:]) < 0.12
    )
    released = max(d.sensordata[:2]) < 0.04 and a.pose[4] >= 32 and a.pose[2] >= 30
    data = dict(
        status="observed",
        lifted=bool(a.lifted),
        carried=bool(a.crossed),
        settled=bool(settled),
        released=bool(released),
        error_mm=round(err, 3),
    )
    if at_home:
        data["mass_g"] = a.scale()
    if settled and released and err <= 5 and a.lifted and a.crossed:
        data["status"] = "delivered"
    return data


def inspect(a, level, args):
    site = args["site"]
    if level == "L1":
        s = args["skill"]
        mode = "scan" if s.startswith("scan") else "weigh" if s == "weigh" else "press"
        return a.station(site, mode, FORCES[s], 90 if s == "scanY" else 0)
    if level == "L2":
        mode = args["mode"]
        return a.station(
            site,
            mode,
            args["force_N"],
            args["angle_deg"],
            args["length_mm"],
            args["speed_mm_s"],
            args["offset_mm"],
            args["hold_ms"],
        )
    mode = args["read"]
    q = a.pose.copy()
    targets = []
    for dx, dy, dz, da, f, ms in args["path"]:
        q[:4] += [dx, dy, dz, da]
        q[4] = f
        if not (
            abs(q[0]) <= 110
            and abs(q[1]) <= 94
            and -4 <= q[2] <= 45
            and abs(q[3]) <= 10
            and -5 <= f <= 12
            and 80 <= ms <= 2300
        ):
            return bad("指令超出运动范围")
        if mode == "state" and q[2] < 4:
            return bad("免费状态动作仅限抬至或保持在Z≥4")
        targets.append((q.copy(), ms))
    chunks = []
    for i, (target, ms) in enumerate(targets):
        chunks.append(
            a.move(
                target,
                ms,
                "p" + str(i + 1),
                site,
                linear=(mode == "scan" and i == len(targets) - 1),
            )
        )
    if a.halted:
        return dict(status="safety_stop", reason=a.halted)
    if mode == "state":
        return dict(status="state")
    if mode == "scan":
        return a.read(
            site, mode, [r for chunk in chunks[:-1] for r in chunk], chunks[-1]
        )
    return a.read(site, mode, [r for chunk in chunks for r in chunk], [])


def act(a, level, args):
    if a.halted:
        return dict(status="safety_stop", reason=a.halted)
    result = (transport if a.carry else inspect)(a, level, args)
    result["state"] = a.state()
    return result


class View(Camera):
    def shot(self, kind):
        if kind == "wrist":
            return super().shot(kind)
        c, b = self.cam, self.b
        if kind == "board":
            c.lookat[:] = (X0, 0, 0.089)
            c.distance = 0.252 if len(b.c["objects"]) == 1 and not b.carry else 0.329
            c.azimuth, c.elevation = 90, -50 if not b.carry else -61
            w, h = 672, 384
        else:
            c.lookat[:] = (0.457, 0, 0.206)
            c.distance, c.azimuth, c.elevation = 0.71, 116, -26
            w, h = 624, 384
        mj.mjv_updateScene(
            b.m, b.d, self.opt, None, c, mj.mjtCatBit.mjCAT_ALL, self.scene
        )
        self.scene.flags[mj.mjtRndFlag.mjRND_FOG] = 0
        self.scene.flags[mj.mjtRndFlag.mjRND_SHADOW] = int(kind == "board")
        rect = mj.MjrRect(0, 0, w, h)
        mj.mjr_render(rect, self.scene, self.context)
        raw = np.empty((h, w, 3), np.uint8)
        mj.mjr_readPixels(raw, None, rect, self.context)
        return np.ascontiguousarray(raw[::-1])

    def opening(self, path):
        b = self.b
        q = b.d.qpos.copy()
        # Tare the display height so two otherwise identical samples render identically.
        b.d.qpos[0] = 1.3
        if not b.carry:
            b.d.qpos[31:] = 0
        mj.mj_forward(b.m, b.d)
        self.snapshot("board", path)
        b.d.qpos[:] = q
        mj.mj_forward(b.m, b.d)


class Recorder:
    def __init__(self, cam, base):
        self.cam = cam
        self.base = base
        self.n = 0
        self.series = []

    def __call__(self, row):
        b = self.cam.b
        v = {
            **row,
            **dict(zip(("cmd_x", "cmd_y", "cmd_z", "yaw", "hand"), b.pose)),
            **{"q" + str(i): x for i, x in enumerate(b.d.qpos[:31])},
        }
        if not self.n:
            self.file = self.base.with_suffix(".csv").open("w", newline="")
            self.writer = csv.writer(self.file)
            self.writer.writerow(v)
            self.clip = imageio_ffmpeg.write_frames(
                str(self.base.with_suffix(".mp4")),
                (624, 384),
                fps=10,
                codec="libx264",
                quality=6,
                output_params=[
                    "-threads",
                    "1",
                    "-preset",
                    "veryfast",
                    "-movflags",
                    "+faststart",
                ],
            )
            self.clip.send(None)
        self.writer.writerow(
            [z if isinstance(z, str) else round(float(z), 7) for z in v.values()]
        )
        if self.n % 20 == 0:
            self.clip.send(self.cam.shot("observer"))
        if self.n % 4 == 0:
            self.series.append(
                nums([row["t"], row["F"], row["F2"], row.get("obj_z", row.get("sink"))])
            )
        self.n += 1

    def close(self):
        if self.n:
            self.file.close()
            self.clip.close()
            self.cam.snapshot("wrist", self.base.with_suffix(".jpg"))


def serve():
    cam = None
    try:
        for line in sys.stdin:
            m = json.loads(line)
            root = Path(m["folder"])
            if m["cmd"] == "setup":
                if cam:
                    cam.close()
                    cam = None
                a = Arm(m["case"])
                cam = View(a)
                cam.opening(root / "board.jpg")
                result = True
            else:
                rec = Recorder(cam, root / f"{m['index']:02d}")
                a.emit = rec
                try:
                    obs = act(a, m["level"], m["args"])
                finally:
                    rec.close()
                result = dict(obs=obs, media=bool(rec.n), series=rec.series)
            print(json.dumps(result, allow_nan=False), flush=True)
    finally:
        if cam:
            cam.close()


if __name__ == "__main__":
    serve()
