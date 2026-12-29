"""MuJoCo process for parameterized exploration and direct Cartesian control."""

import csv
import json
import sys
from importlib import import_module
from pathlib import Path

import imageio_ffmpeg
import mujoco as mj
import numpy as np

from bench import FINGERS
from build_scene import ARM_HOME, initial_q, pose
from material_bench.rig import Camera, Plant


def numbers(a, n=3):
    return [round(float(x), n) for x in a]


class Station(Plant):
    def prepare(self, c):
        self.c = c
        self.finger = "index"
        self.tip = self.m.site("tip_index").id
        self.channel = FINGERS.index("index")
        self.select_slot("B")
        self.hand = np.array(pose("ff"))
        self.kin.qpos[:] = initial_q(self.m, list(ARM_HOME) + list(self.hand))
        mj.mj_forward(self.m, self.kin)
        self.tip_offset = self.kin.site_xpos[self.tip] - self.kin.site_xpos[self.site]

    def select_slot(self, slot):
        self.slot = slot
        self.pair = frozenset(
            (self.m.geom("pad_index").id, self.m.geom("face_" + slot).id)
        )
        self.travel = self.m.sensor("travel_" + slot).adr[0]

    def state(self):
        return dict(
            tip_world_mm=numbers(self.d.site_xpos[self.tip] * 1000),
            arm_rad=numbers(self.d.qpos[:7], 4),
            FFJ3_rad=round(float(self.d.joint("rh_FFJ3").qpos[0]), 5),
            fingertip_N=numbers(self.d.sensordata[:5]),
            sim_s=round(float(self.d.time), 4),
        )


class Recorder:
    def __init__(self, folder, n, cam):
        self.cam = cam
        self.root = folder / f"{n:02}"
        self.series = []
        self.clip = None
        self.recorded = False
        self.idx = 0
        self.stream = None

    def __call__(self, row, capture=False):
        if self.clip is None:
            self.clip = imageio_ffmpeg.write_frames(
                str(self.root.with_suffix(".mp4")),
                (720, 448),
                fps=15,
                codec="libx264",
                quality=6,
                output_params=[
                    "-preset",
                    "veryfast",
                    "-threads",
                    "2",
                    "-movflags",
                    "+faststart",
                ],
            )
            self.clip.send(None)
            self.stream = self.root.with_suffix(".csv").open("w", newline="")
            self.csv = csv.writer(self.stream)
            self.csv.writerow(
                [
                    *vars(row),
                    "nearest",
                    "yaw_deg",
                    "ffj3_rad",
                    *[f"cmd_{j}" for j in range(1, 8)],
                    "cmd_ffj3_rad",
                ]
            )
        b = self.cam.b
        self.csv.writerow(
            [
                *[
                    round(float(x), 7) if k != "stage" else x
                    for k, x in vars(row).items()
                ],
                b.slot,
                round(float(getattr(b, "yaw", 0)), 4),
                round(float(b.d.joint("rh_FFJ3").qpos[0]), 5),
                *numbers(b.d.ctrl[:7], 6),
                round(float(b.d.ctrl[15]), 6),
            ]
        )
        if self.idx % 16 == 0:
            self.clip.send(self.cam.shot("observer"))
        if self.idx % 5 == 0:
            self.series.append(
                numbers([row.time_s, row.normal_N, row.tangent_N, row.travel_mm])
            )
        self.idx += 1
        if capture:
            self.cam.snapshot("wrist", self.root.with_suffix(".jpg"))
            self.recorded = True

    def close(self):
        if self.clip is not None:
            self.clip.close()
            self.stream.close()
            if not self.recorded:
                self.cam.snapshot("wrist", self.root.with_suffix(".jpg"))


def main(level):
    b = import_module("levels." + level.lower()).Controller()
    cam = Camera(b)
    try:
        for line in sys.stdin:
            m = json.loads(line)
            folder = Path(m["folder"])
            if m["cmd"] == "setup":
                b.configure(m["case"])
                cam.opening(folder / "board.jpg")
                b.prepare(m["case"])
                out = True
            else:
                record = Recorder(folder, m["index"], cam)
                try:
                    obs = b.execute(m["tool"], m["args"], record)
                finally:
                    record.close()
                out = dict(obs=obs, media=bool(record.idx), series=record.series)
            print(json.dumps(out, allow_nan=False), flush=True)
    finally:
        cam.close()


if __name__ == "__main__":
    main(sys.argv[1])
