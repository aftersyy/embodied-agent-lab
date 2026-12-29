"""Headless MuJoCo plant and two camera frames. SDK calls are serialized by runner."""

import math
from pathlib import Path

import mujoco as mj
import numpy as np

from bench import Action, Workbench, report
from build_scene import SAMPLES
from live.match import save_sensor_log, set_board


class Plant(Workbench):
    def __init__(self):
        self.offset = 0
        self.tracks = None
        super().__init__()

    def sample_center(self, action):
        x, y = super().sample_center(action)
        return x, y + self.offset / 1000

    def configure(self, case):
        self.tracks = case.get("tracks")
        set_board(self, case["layout"])
        for s in SAMPLES:
            self.m.geom_matid[self.m.geom("seat_" + s).id] = self.m.mat(
                "cyan" if s in case.get("marks", []) else "tray"
            ).id
        self.reset()

    def _tick(self, stage):
        if self.tracks is not None:
            # A piecewise surface. Select by measured tip position, never a model answer.
            y = self.d.site_xpos[self.tip, 1] - SAMPLES[self.slot][1]
            self.m.geom("face_" + self.slot).friction[0] = self.tracks[
                0 if y < -0.01 else 2 if y > 0.01 else 1
            ]
        return super()._tick(stage)

    def take(self, mode, site, render=None):
        self.slot, force, self.offset = site
        action = Action(self.slot, "index", mode, force)
        rows = []
        for i, row in enumerate(self.run(action)):
            rows.append(row)
            if render is not None:
                render(i, row)
        r = report(action, rows)
        if (
            r["other_contacts"]
            or r["min_reading_N"] < 0.8 * force
            or abs(r["press_N"] - force) > 0.055
            or r["max_N"] > 1.35 * force
            or (mode == "slide" and (r["slide_mm"] < 4 or r["normal_N"] < 0.8 * force))
        ):
            raise ValueError(f"plant calibration failed for {site} / {mode}: {r}")
        obs = {
            "hold_N": round(r["press_N"], 3),
            "compression_mm": round(r["compression_mm"], 2),
        }
        if mode == "slide":
            obs.update(
                normal_N=round(r["normal_N"], 3), tangent_N=round(r["tangent_N"], 3)
            )
        if not all(math.isfinite(v) for v in obs.values()):
            raise ValueError("non-finite")
        return obs, action, rows


class Camera:
    def __init__(self, b):
        import glfw

        self.glfw = glfw
        if not glfw.init():
            raise RuntimeError("GLFW unavailable")
        glfw.window_hint(glfw.VISIBLE, 0)
        self.window = glfw.create_window(64, 64, "MaterialSense sensors", None, None)
        glfw.make_context_current(self.window)
        self.b = b
        self.context = mj.MjrContext(b.m, mj.mjtFontScale.mjFONTSCALE_100)
        mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_OFFSCREEN, self.context)
        self.scene = mj.MjvScene(b.m, maxgeom=2000)
        self.cam = mj.MjvCamera()
        mj.mjv_defaultFreeCamera(b.m, self.cam)
        self.opt = mj.MjvOption()
        self.opt.geomgroup[3:] = 0

    def shot(self, kind):
        c = self.cam
        b = self.b
        if kind == "top":
            c.lookat[:] = (0.505, 0, 0.066)
            c.distance, c.azimuth, c.elevation = 0.49, 90, -89.9
            w, h = 544, 384
        elif kind == "wrist":
            mount = b.d.site("attachment_site")
            r = mount.xmat.reshape(3, 3)
            eye = mount.xpos + r @ np.array([-0.123, -0.152, 0.134])
            target = mount.xpos + r @ np.array([-0.032, 0, 0.239])
            v = target - eye
            c.lookat[:] = target
            c.distance = np.linalg.norm(v)
            c.azimuth = np.degrees(np.arctan2(v[1], v[0]))
            c.elevation = np.degrees(np.arctan2(v[2], np.hypot(v[0], v[1])))
            w, h = 480, 320
        else:
            c.lookat[:] = (0.295, 0, 0.317)
            c.distance, c.azimuth, c.elevation = 1.33, 112, -22
            w, h = 720, 448
        mj.mjv_updateScene(
            b.m, b.d, self.opt, None, c, mj.mjtCatBit.mjCAT_ALL, self.scene
        )
        self.scene.flags[mj.mjtRndFlag.mjRND_FOG] = 0
        self.scene.flags[mj.mjtRndFlag.mjRND_SHADOW] = kind != "observer"
        rect = mj.MjrRect(0, 0, w, h)
        mj.mjr_render(rect, self.scene, self.context)
        raw = np.empty((h, w, 3), dtype=np.uint8)
        mj.mjr_readPixels(raw, None, rect, self.context)
        return np.ascontiguousarray(raw[::-1])

    def opening(self, path):
        # Park the arm to give the fixed inspection camera an unobstructed view.
        self.b.d.qpos[0] = 1.13
        mj.mj_forward(self.b.m, self.b.d)
        self.snapshot("top", path)
        self.b.reset()

    def snapshot(self, kind, path):
        from PIL import Image

        Image.fromarray(self.shot(kind)).save(path, quality=90)

    def action(self, folder, index, mode, site):
        import imageio_ffmpeg

        target = folder / f"{index:02d}"
        clip = imageio_ffmpeg.write_frames(
            str(target.with_suffix(".mp4")),
            (720, 448),
            fps=12,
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
        clip.send(None)
        trace = []

        def draw(i, row):
            if i % 32 == 0:
                clip.send(self.shot("observer"))
            if i % 5 == 0:
                trace.append(
                    [
                        round(row.time_s, 3),
                        round(float(row.normal_N), 3),
                        round(float(row.tangent_N), 3),
                        round(float(row.travel_mm), 3),
                    ]
                )
            if i == (644 if mode == "slide" else 495):
                self.snapshot("wrist", target.with_suffix(".jpg"))

        try:
            obs, action, rows = self.b.take(mode, site, draw)
        finally:
            clip.close()
        save_sensor_log(folder, index, action, rows)
        return obs, trace

    def close(self):
        self.context.free()
        self.glfw.destroy_window(self.window)
        self.glfw.terminate()


def serve():
    import json
    import sys

    b = Plant()
    cam = Camera(b)
    try:
        for line in sys.stdin:
            m = json.loads(line)
            folder = Path(m["folder"])
            if m["cmd"] == "setup":
                b.configure(m["case"])
                cam.opening(folder / "board.jpg")
                out = True
            else:
                out = cam.action(folder, m["index"], m["mode"], m["site"])
            print(json.dumps(out, allow_nan=False), flush=True)
    finally:
        cam.close()


if __name__ == "__main__":
    serve()
