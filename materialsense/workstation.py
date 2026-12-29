"""Tactile Lab native MuJoCo viewer. The GUI and CLI share the same controller."""

import argparse
import time
from dataclasses import replace

import glfw
import mujoco as mj
import numpy as np
from PIL import Image

from bench import FRAME, Action, Workbench, report
from build_scene import HERE, SAMPLES
from controls import DARK, LIGHT, Panel, header, instruments, settings
from experiment import save

WIDTH, HEIGHT = 1360, 840
OUT = HERE / "output"


class Lab:
    def __init__(self, hidden=False):
        self.hidden = hidden
        if not glfw.init():
            raise RuntimeError(
                "GLFW requires a logged-in desktop. Use experiment.py for headless runs."
            )
        mode = glfw.get_video_mode(glfw.get_primary_monitor())
        glfw.window_hint(glfw.VISIBLE, not hidden)
        glfw.window_hint(glfw.SAMPLES, 4)
        self.win = glfw.create_window(
            min(WIDTH, mode.size.width - 65),
            min(HEIGHT, mode.size.height - 95),
            "触觉探索实验台   ·   Tactile Lab",
            None,
            None,
        )
        if not self.win:
            raise RuntimeError("The OpenGL window could not be created.")
        glfw.make_context_current(self.win)
        glfw.swap_interval(0 if hidden else 1)
        self.b = Workbench()
        self.m = self.b.m
        self.ctx = mj.MjrContext(self.m, mj.mjtFontScale.mjFONTSCALE_150)
        mj.mjr_setBuffer(
            mj.mjtFramebuffer.mjFB_OFFSCREEN
            if hidden
            else mj.mjtFramebuffer.mjFB_WINDOW,
            self.ctx,
        )
        self.opt = mj.MjvOption()
        self.opt.geomgroup[3:] = 0
        self.scene = mj.MjvScene(self.m, maxgeom=2000)
        self.cam = mj.MjvCamera()
        self.action = Action()
        self.last_saved = None
        self.view = 0
        self.follow = False
        self.drag = None
        self.cw = self.ch = self.top = 0
        self.hits = []
        self.dirty = True
        self.reset()
        self.camera(0)
        glfw.set_key_callback(self.win, self.key)
        glfw.set_mouse_button_callback(self.win, self.click)
        glfw.set_cursor_pos_callback(self.win, self.cursor)
        glfw.set_scroll_callback(self.win, self.scroll)
        glfw.set_window_refresh_callback(
            self.win, lambda win: setattr(self, "dirty", True)
        )
        glfw.set_framebuffer_size_callback(
            self.win, lambda win, w, h: setattr(self, "dirty", True)
        )

    def reset(self):
        self.busy = self.paused = False
        self.steps = None
        self.rows = []
        self.result = None
        self.b.reset()
        self.dirty = True

    def camera(self, i):
        self.view = i
        self.follow = i == 1
        cam = self.cam
        mj.mjv_defaultFreeCamera(self.m, cam)
        if i == 0:
            cam.distance, cam.azimuth, cam.elevation = 1.31, 112, -22
            cam.lookat[:] = (0.285, 0, 0.322)
        elif i == 1:
            cam.distance, cam.azimuth, cam.elevation = 0.48, 118, -22
        else:
            cam.distance, cam.azimuth, cam.elevation = 1.18, 90, -86
            cam.lookat[:] = (0.29, 0, 0.24)
        self.dirty = True

    def activate(self, key, value=None):
        if key == "view":
            self.camera(value)
        elif key == "reset":
            self.reset()
        elif key == "run":
            if self.busy:
                self.paused = not self.paused
            else:
                self.reset()
                self.steps = self.b.run(self.action)
                self.busy = True
        elif not self.busy:
            self.action = replace(self.action, **{key: value})
            self.reset()
        self.dirty = True

    def tick(self, count):
        if not self.busy or self.paused:
            return
        for _ in range(count):
            row = next(self.steps, None)
            if row is None:
                self.result = report(self.action, self.rows)
                self.busy = False
                if not self.hidden:
                    self.last_saved = save(self.rows, self.result)
                    print("已保存", self.last_saved, flush=True)
                break
            self.rows.append(row)
        self.dirty = True

    def key(self, win, k, code, event, mods):
        if event != glfw.PRESS:
            return
        if k == glfw.KEY_ESCAPE:
            glfw.set_window_should_close(win, 1)
        if k in (glfw.KEY_ENTER, glfw.KEY_SPACE):
            self.activate("run")
        if k == glfw.KEY_R:
            self.reset()
        if glfw.KEY_A <= k <= glfw.KEY_F:
            self.activate("sample", chr(k))
        if glfw.KEY_1 <= k <= glfw.KEY_3:
            self.camera(k - glfw.KEY_1)

    def click(self, win, button, evt, mods):
        if evt == glfw.RELEASE:
            self.drag = None
            return
        x, y = glfw.get_cursor_pos(win)
        for left, top, w, h, kind, val in self.hits:
            if left <= x <= left + w and top <= y <= top + h:
                if button == glfw.MOUSE_BUTTON_LEFT:
                    self.activate(kind, val)
                return
        if self.inside(x, y):
            self.drag = (button, x, y)

    def inside(self, x, y):
        return 0 <= x < self.cw and self.top < y < self.top + self.ch

    def cursor(self, win, x, y):
        if self.drag is None:
            return
        btn, sx, sy = self.drag
        self.drag = (btn, x, y)
        move = btn == glfw.MOUSE_BUTTON_RIGHT
        if move:
            self.follow = False
        action = mj.mjtMouse.mjMOUSE_MOVE_V if move else mj.mjtMouse.mjMOUSE_ROTATE_V
        mj.mjv_moveCamera(
            self.m, action, (x - sx) / self.ch, (y - sy) / self.ch, self.scene, self.cam
        )
        self.dirty = True

    def scroll(self, win, x, y):
        if self.inside(*glfw.get_cursor_pos(win)):
            self.cam.distance = np.clip(
                self.cam.distance * np.exp(-y * 0.07), 0.14, 3.0
            )
            self.dirty = True

    def draw(self):
        if self.hidden:
            width, height = WIDTH, HEIGHT
            scale = 1.0
        else:
            width, height = glfw.get_framebuffer_size(self.win)
            if min(width, height) <= 0:
                return
            scale = width / max(1, glfw.get_window_size(self.win)[0])
        # Flexible layout with a minimum logical width; keep hit boxes in screen points.
        u = min(height / 788, width / 1120, scale * 1.13)
        u = max(0.15, u)
        right = round(362 * u)
        top = round(66 * u)
        bottom = round(157 * u)
        left = width - right
        main_height = height - top - bottom
        self.top, self.cw, self.ch = top / scale, left / scale, main_height / scale
        if self.follow:
            name = self.action.finger if self.rows else "index"
            self.cam.lookat[:] = self.b.d.site("tip_" + name).xpos + [0, 0, 0.065]
        for s in SAMPLES:
            mat = "cyan" if s == self.action.sample else "tray"
            self.m.geom_matid[self.m.geom("seat_" + s).id] = self.m.mat(mat).id
        mj.mjv_updateScene(
            self.m,
            self.b.d,
            self.opt,
            None,
            self.cam,
            mj.mjtCatBit.mjCAT_ALL,
            self.scene,
        )
        self.scene.flags[mj.mjtRndFlag.mjRND_FOG] = 0
        mj.mjr_render(mj.MjrRect(0, bottom, left, main_height), self.scene, self.ctx)
        hits = []
        for x, y, pw, ph, color, draw in [
            (0, 0, width, top, LIGHT, header),
            (0, height - bottom, left, bottom, LIGHT, settings),
            (left, top, right, height - top, DARK, instruments),
        ]:
            p = Panel((x / u, y / u, pw / u, ph / u), color, hits, u)
            draw(self, p)
            mj.mjr_drawPixels(
                p.pixels().ravel(),
                None,
                mj.MjrRect(x, height - y - ph, pw, ph),
                self.ctx,
            )
        self.hits = [
            (x * u / scale, y * u / scale, ww * u / scale, hh * u / scale, k, v)
            for x, y, ww, hh, k, v in hits
        ]
        if not self.hidden:
            glfw.swap_buffers(self.win)
        self.dirty = False

    def capture(self):
        self.draw()
        raw = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
        mj.mjr_readPixels(raw, None, mj.MjrRect(0, 0, WIDTH, HEIGHT), self.ctx)
        return np.ascontiguousarray(raw[::-1])

    def loop(self):
        self.draw()
        mark = time.perf_counter()
        while not glfw.window_should_close(self.win):
            active = self.busy and not self.paused
            if active:
                glfw.poll_events()
                now = time.perf_counter()
                n = int((now - mark) / FRAME)
                if n:
                    self.tick(min(30, n))
                    mark += n * FRAME
            else:
                glfw.wait_events_timeout(0.15)
                mark = time.perf_counter()
            if self.dirty:
                self.draw()

    def close(self):
        self.ctx.free()
        glfw.destroy_window(self.win)
        glfw.terminate()


def preview(app, video=False):
    OUT.mkdir(exist_ok=True)
    if not video:
        app.activate("run")
        app.tick(640)
        for view, label in [(0, "overview"), (1, "contact")]:
            app.camera(view)
            Image.fromarray(app.capture()).save(OUT / (label + ".png"))
        app.activate("run")
        n = len(app.rows)
        app.tick(20)
        assert app.paused and len(app.rows) == n
        app.activate("run")
        app.tick(600)
        assert (
            app.result
            and app.result["other_contacts"] == 0
            and app.result["final_N"] == 0
        )
        app.reset()
        app.activate("finger", "thumb")
        app.activate("sample", "C")
        app.activate("mode", "press")
        app.activate("force", 1.5)
        app.activate("run")
        app.tick(1100)
        assert app.result["sample"] == "C" and abs(app.result["press_N"] - 1.5) < 0.05
        print("Preview, pause, resume, reset, sensor selection and rerun OK.")
        return
    import imageio_ffmpeg

    encoder = imageio_ffmpeg.write_frames(
        str(OUT / "tactile-lab.mp4"),
        (WIDTH, HEIGHT),
        fps=25,
        codec="libx264",
        macro_block_size=1,
        quality=8,
        output_params=["-movflags", "+faststart"],
    )
    encoder.send(None)
    try:
        for act in (Action(), Action("C", "thumb", "slide", 1.5)):
            app.reset()
            app.action = act
            app.camera(0)
            app.activate("run")
            while app.busy:
                app.tick(8)
                t = app.rows[-1].time_s
                if 1.30 < t < 3.74:
                    if app.view != 1:
                        app.camera(1)
                elif t >= 3.74 and app.view != 0:
                    app.camera(0)
                encoder.send(app.capture())
            frame = app.capture()
            for _ in range(22):
                encoder.send(frame)
    finally:
        encoder.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--video", action="store_true")
    parser.add_argument("--window-test", action="store_true")
    args = parser.parse_args()
    viewer = Lab(hidden=args.preview or args.video)
    try:
        if args.window_test:
            viewer.draw()
            viewer.activate("run")
            viewer.tick(620)
            viewer.draw()
            assert len(viewer.hits) == 21, len(viewer.hits)
            glfw.poll_events()
            print("On-screen window test passed.")
        elif viewer.hidden:
            preview(viewer, args.video)
        else:
            viewer.loop()
    finally:
        viewer.close()
