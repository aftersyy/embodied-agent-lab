"""Numerical servo and instrument readouts. All distances in controller space are in mm."""

import math

import mujoco as mj
import numpy as np

from bench import Workbench, smooth
from build_scene import ARM_HOME, initial_q, pose
from materials_v2.scene import GRIP_Z, KEY, SCALE, TOP, X0, build


def nums(v, n=3):
    return [round(float(x), n) for x in v]


def avg(seq, k, n=4):
    return round(float(np.mean([a[k] for a in seq])), n)


class Arm(Workbench):
    def __init__(self, c):
        self.c = c
        self.carry = c["family"] == "D7"
        self.m = m = build(c)
        self.d = d = mj.MjData(m)
        self.kin = mj.MjData(m)
        self.J = np.zeros((6, m.nv))
        self.site = m.site("attachment_site").id
        self.tip = m.site("tip_index").id
        self.hand = np.array(pose("ff"))
        if self.carry:
            self.hand[10:13] = [0, 0, 0]
        home = ARM_HOME + list(self.hand)
        q = initial_q(m, home)
        d.qpos[:31] = q[:31]
        mj.mj_forward(m, d)
        self.reference = np.asarray(home)
        self.base = d.site_xmat[self.site].copy().reshape(3, 3)
        self.off = (d.site_xpos[self.tip] - d.site_xpos[self.site]).copy()
        self.origin = np.array([X0, 0, GRIP_Z if self.carry else TOP + 0.0095])
        self.pose = np.array(
            [0.0, 0.0, 40.0, 0.0, 42.0] if self.carry else [0.0, 0.0, 20.0, 0.0, 0.0]
        )
        self.reference = self.command(self.pose)
        d.qpos[:31] = initial_q(m, self.reference)[:31]
        d.ctrl[:] = self.reference
        mj.mj_forward(m, d)
        self.inserts = []
        if not self.carry:
            for k, s in c["objects"].items():
                self.inserts.append(
                    (int(m.joint("sink" + k).qposadr[0]), s["k"], s["h"] * 0.001)
                )
        self.halted = None
        self.emit = lambda row: None
        self.peak = 0.0
        self.maxlift = 0.0
        self.lifted = False
        self.crossed = False
        self.wrench = np.zeros(6)
        self.startpos = d.qpos.copy()
        self.reset()

    def reset(self):
        m, d = self.m, self.d
        d.qpos[:] = self.startpos
        d.qvel[:] = 0
        d.time = 0
        mj.mj_forward(m, d)
        mj.mj_step(m, d, nstep=380)
        self.zero = float(d.body("parcel").xpos[2]) if self.carry else 0

    def command(self, p):
        a, b = np.deg2rad(p[3]), p[4]
        rot = np.array(
            [[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]
        )
        self.start_R = (rot @ self.base).ravel()
        hand = self.hand.copy()
        if self.carry:
            s = math.asin((b - 3) / 192)
            hand[7], hand[10] = -s, s
            off = self.off + [-0.011, 0, -0.002 + 0.096 * (1 - math.cos(s))]
        else:
            f = math.radians(b)
            hand[8] = f
            off = self.off + [0, 0.096 * math.sin(f), 0.096 * (1 - math.cos(f))]
        return np.r_[self.ik(self.origin + p[:3] * 0.001 - rot @ off), hand]

    def part(self):
        d = self.d
        return np.array(d.body("parcel").xpos - [X0, 0, self.zero]) * 1000

    def state(self):
        d = self.d
        data = dict(
            command=nums(self.pose),
            actual_tip_mm=nums((d.site("tip_index").xpos - self.origin) * 1000),
            arm_rad=nums(d.qpos[:7], 4),
            finger_J4_deg=nums(
                [np.degrees(d.joint("rh_" + i + "J4").qpos[0]) for i in ["FF", "MF"]]
            ),
            FFJ3_deg=round(float(np.degrees(d.joint("rh_FFJ3").qpos[0])), 3),
            sim_s=round(d.time, 4),
        )
        if self.carry:
            data.update(
                other_tip_mm=nums((d.site("tip_middle").xpos - self.origin) * 1000),
                object_xyz_mm=nums(self.part()),
                fingers_N=nums(d.sensordata[:2]),
                peak_N=round(self.peak, 3),
                highest_mm=round(self.maxlift, 2),
            )
        return data

    def tick(self, p, stage, site="A"):
        m, d = self.m, self.d
        try:
            self.reference = self.command(p)
        except RuntimeError:
            self.halted = "机械臂不可达"
            return None
        self.pose = np.asarray(p, dtype=float)
        d.ctrl[:] = self.reference
        peak = 0.0
        if self.carry:
            for _ in range(5):
                mj.mj_step(m, d)
                peak = max(peak, float(d.sensordata[0]), float(d.sensordata[1]))
        else:
            for _ in range(5):
                for j, k, h in self.inserts:
                    d.qfrc_applied[j] = k * max(-d.qpos[j] - h, 0)
                mj.mj_step(m, d)
                peak = max(peak, float(d.sensordata[0]))
        self.peak = max(peak, self.peak)
        tip = (d.site_xpos[self.tip] - self.origin) * 1000
        r = dict(
            t=d.time,
            stage=stage,
            site=site,
            x=tip[0],
            y=tip[1],
            z=tip[2],
            F=d.sensordata[0],
            F2=d.sensordata[1],
            peak=peak,
        )
        if self.carry:
            x, y, z = self.part()
            self.maxlift = max(self.maxlift, z)
            if z >= 18 and min(d.sensordata[:2]) > 0.15:
                self.lifted = True
            if z >= 15 and np.hypot(x, y) > 35 and min(d.sensordata[:2]) > 0.15:
                self.crossed = True
            r.update(obj_x=x, obj_y=y, obj_z=z)
            if peak > self.c["cap"]:
                self.halted = "夹力超过质检上限"
            if d.body("parcel").xmat[8] < 0.90:
                self.halted = "物品倾倒"
        else:
            sink = -1000 * d.joint("sink" + site).qpos[0]
            tare = -d.joint("scale" + site).qpos[0]
            r.update(
                sink=sink,
                scale=tare * SCALE * 1000 / 9.81,
                profile=tip[2] + sink + tare * 1000,
                key=-1000 * d.joint("switch" + site).qpos[0],
            )
            if peak > 4.8:
                self.halted = "按压力超过4.8N"
        self.emit(r)
        return r

    def move(self, target, ms, stage, site="A", linear=False, reg=None):
        start = self.pose.copy()
        target = np.asarray(target, float)
        delta = target - start
        n = max(
            1,
            round(ms / 5),
            math.ceil(np.linalg.norm(delta[:2]) / 0.90),
            math.ceil(abs(delta[2]) / 0.25),
            math.ceil(abs(delta[4]) / (0.16 if not self.carry else 0.30)),
        )
        seq = []
        for i in range(1, n + 1):
            if self.halted:
                break
            p = start + delta * (i / n if linear else smooth(i / n))
            if reg is not None:
                p[2] = np.clip(
                    self.pose[2]
                    + np.clip(0.052 * (self.d.sensordata[0] - reg), -0.042, 0.042),
                    -5,
                    0.4,
                )
            r = self.tick(p, stage, site)
            if r is not None:
                seq.append(r)
        return seq

    def hold(self, ms, stage="hold", **kw):
        return self.move(self.pose.copy(), ms, stage, **kw)

    def scale(self):
        d, m = self.d, self.m
        normal = 0
        for i, ct in enumerate(d.contact):
            if m.geom("table2").id in ct.geom and m.geom("sole").id in ct.geom:
                mj.mj_contactForce(m, d, i, self.wrench)
                normal += float(self.wrench[0])
        return round(normal * 1000 / 9.81, 1)

    def station(
        self, site, mode, force=2.4, direction=0, length=36, speed=22, offset=0, ms=450
    ):
        x = self.c["objects"][site]["x"]
        angle = np.deg2rad(direction)
        v = np.array([math.cos(angle), math.sin(angle)])
        if mode != "scan":
            length = 0
        start = (
            np.array([x, KEY if mode == "weigh" else 0])
            + np.array([-v[1], v[0]]) * offset
            - v * length / 2
        )
        p = self.pose.copy()
        p[2] = 12.0
        self.move(p, 320, "clear", site)
        self.move([*start, 12, 0, 0], 420, "align", site)
        self.move([*start, 0.25, 0, 0], 440, "approach", site)
        self.hold(520, "load", site=site, reg=force)
        steady = self.hold(ms, "hold", site=site, reg=force)
        sweep = []
        if mode == "scan":
            sweep = self.move(
                [*(start + v * length), self.pose[2], 0, 0],
                length / speed * 1000,
                "scan",
                site,
                linear=True,
                reg=force,
            )
        return self.read(site, mode, steady, sweep)

    def read(self, site, mode, steady, sweep):
        if self.halted:
            return dict(status="safety_stop", reason=self.halted)
        q = steady[-30:]
        x = self.c["objects"][site]["x"]

        def poor(reason):
            return dict(status="miss", site=site, mode=mode, reason=reason)

        if (
            len(q) < 26
            or min(z["F"] for z in q) < 0.18
            or np.ptp([z["F"] for z in q]) > 0.18
        ):
            return poor("静置接触不足或力不稳定")
        f = avg(q, "F", 3)
        if mode == "weigh":
            if (
                abs(avg(q, "x") - x) > 15
                or abs(avg(q, "y") - KEY) > 9
                or avg(q, "key") < 0.25
            ):
                return poor("未压到称重键")
            result = dict(mass_g=avg(q, "scale", 1))
        elif mode == "press":
            if abs(avg(q, "x") - x) > 11 or abs(avg(q, "y")) > 11:
                return poor("按压未在中央窗口")
            result = dict(depth_mm=avg(q, "sink", 3))
        else:
            if len(sweep) < 80:
                return poor("扫程太短")
            dx, dy, z, fs = np.array(
                [[r["x"] - x, r["y"], r["profile"], r["F"]] for r in sweep]
            ).T
            if max(abs(dx).max(), abs(dy).max()) > 25.7 or np.mean(fs > 0.10) < 0.75:
                return poor("扫纹越界或中途脱离")
            t = np.hypot(dx - dx[0], dy - dy[0])
            if t[-1] < 20:
                return poor("有效行程小于20mm")
            # Travel between peaks measured on the tip relative to the compliant insert.
            centres = []
            for ix in np.split(
                np.where(z > -0.17)[0],
                np.where(np.diff(np.where(z > -0.17)[0]) > 1)[0] + 1,
            ):
                if len(ix) > 1 and ix[0] != 0 and ix[-1] != len(t) - 1:
                    centres.append(float((t[ix[0]] + t[ix[-1]]) / 2))
            gap = (
                round(float(np.median(np.diff(centres))), 2)
                if len(centres) >= 2
                else None
            )
            result = dict(
                path_mm=round(float(t[-1]), 2),
                peak_locations_mm=nums(centres, 2),
                interval_mm=gap,
                span_mm=round(float(np.ptp(z)), 3),
                relative_um=nums((z[:: max(1, len(t) // 40)] - z.max()) * 1000, 0),
            )
        return dict(status="measured", site=site, mode=mode, hold_N=f, **result)
