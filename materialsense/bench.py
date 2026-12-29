"""Closed-loop tactile workstation. Model parameters never enter the feedback law."""

from dataclasses import asdict, dataclass

import mujoco as mj
import numpy as np

from build_scene import ARM_HOME, PADS, RADII, SAMPLES, XML, Z, initial_q, pose

FINGERS = tuple(PADS.values())
CODE = {v: k for k, v in PADS.items()}
FRAME = 0.005  # controller at 200 Hz; five physics steps per update
SLIDE_SPEED = 0.01


@dataclass(frozen=True)
class Action:
    sample: str = "B"
    finger: str = "index"
    mode: str = "slide"
    force: float = 2.0

    def __post_init__(self):
        if (
            self.sample not in SAMPLES
            or self.finger not in CODE
            or self.mode not in ("press", "slide")
        ):
            raise ValueError("Expected sample A..F, a valid finger, and press or slide")
        if not 1 <= self.force <= 2:
            raise ValueError("Normal force must be between 1 and 2 N")


@dataclass
class Frame:
    time_s: float
    stage: str
    normal_N: float
    tangent_N: float
    travel_mm: float
    tip_x_mm: float
    tip_y_mm: float
    tip_z_mm: float
    index_N: float
    middle_N: float
    ring_N: float
    little_N: float
    thumb_N: float
    other_contacts: int
    peak_N: float
    low_N: float


def smooth(t):
    return t**3 * (10.0 + t * (-15.0 + 6.0 * t))


def report(action, rows):
    static = [r for r in rows if r.stage == "hold"][-50:]
    moving = [r for r in rows if r.stage == "slide"]
    section = moving[80:-10] if moving else static

    def mean(records, field):
        return float(np.mean([getattr(r, field) for r in records]))

    fn = mean(section, "normal_N")
    ft = mean(section, "tangent_N")
    return dict(
        **asdict(action),
        press_N=mean(static, "normal_N"),
        compression_mm=mean(static, "travel_mm"),
        normal_N=fn,
        tangent_N=ft,
        ratio=ft / fn if moving and fn > 0.05 else None,
        slide_mm=moving[-1].tip_x_mm - moving[0].tip_x_mm if moving else 0.0,
        max_N=max(r.peak_N for r in rows),
        min_reading_N=min(r.low_N for r in (static + moving)),
        final_N=rows[-1].normal_N,
        other_contacts=sum(r.other_contacts for r in rows),
        elapsed_sim_s=rows[-1].time_s,
    )


class Workbench:
    """One shared mechanical model with a separate kinematics scratch state."""

    def __init__(self):
        self.m = mj.MjModel.from_xml_path(str(XML))
        self.d = mj.MjData(self.m)
        self.kin = mj.MjData(self.m)
        self.J = np.zeros((6, self.m.nv))
        self.site = self.m.site("attachment_site").id
        self.wrench = np.zeros(6)
        self.nsteps = round(FRAME / self.m.opt.timestep)
        self.reset()

    def reset(self):
        mj.mj_resetDataKeyframe(self.m, self.d, 0)
        mj.mj_forward(self.m, self.d)
        self.start_R = self.d.site_xmat[self.site].copy()
        self.start_ctrl = self.d.ctrl.copy()
        self.reference = self.start_ctrl.copy()

    def ik(self, target):
        # Damped least squares, keeping the Panda flange vertical. Only the
        # virtual scratch data is changed, never the simulated robot state.
        m, k = self.m, self.kin
        k.qpos[:7] = self.reference[:7]
        for _ in range(60):
            mj.mj_kinematics(m, k)
            mj.mj_comPos(m, k)
            link = m.body("attachment").id
            pos = k.xpos[link]
            R = k.xmat[link].reshape(3, 3)
            delta = self.start_R.reshape(3, 3) @ R.T
            err = np.array(
                [
                    *(target - pos),
                    (delta[2, 1] - delta[1, 2]) * 0.5,
                    (delta[0, 2] - delta[2, 0]) * 0.5,
                    (delta[1, 0] - delta[0, 1]) * 0.5,
                ]
            )
            if max(abs(err)) < 2e-7:
                return k.qpos[:7].copy()
            mj.mj_jac(m, k, self.J[:3], self.J[3:], pos, link)
            jac = self.J[:, :7]
            dq = jac.T @ np.linalg.solve(jac @ jac.T + 1e-5 * np.eye(6), err)
            k.qpos[:7] = np.clip(
                k.qpos[:7] + np.clip(dq, -0.15, 0.15),
                m.jnt_range[:7, 0] + 0.005,
                m.jnt_range[:7, 1] - 0.005,
            )
        raise RuntimeError(f"Unreachable target {target}")

    def _tick(self, stage):
        m, d = self.m, self.d
        d.ctrl[:] = self.reference
        bad = 0
        peak = 0.0
        low = np.inf
        for _ in range(self.nsteps):
            mj.mj_step(m, d)
            low = min(low, d.sensordata[self.channel])
            if d.ncon:
                peak = max(peak, float(d.sensordata[self.channel]))
                for c in d.contact:
                    if frozenset(c.geom) != self.pair:
                        bad += 1
        ft = 0.0
        for i, c in enumerate(d.contact):
            if frozenset(c.geom) == self.pair:
                mj.mj_contactForce(m, d, i, self.wrench)
                ft += np.hypot(self.wrench[1], self.wrench[2])
        fns = d.sensordata[:5]
        return Frame(
            d.time,
            stage,
            fns[self.channel],
            ft,
            -1000 * d.sensordata[self.travel],
            *(d.site_xpos[self.tip] * 1000),
            *fns,
            bad,
            peak,
            low,
        )

    def _move(self, command, duration, stage):
        start = self.reference.copy()
        n = round(duration / FRAME)
        for i in range(1, n + 1):
            self.reference = start + (command - start) * smooth(i / n)
            yield self._tick(stage)

    def sample_center(self, action):
        """Override to probe another physical point on a specimen."""
        return SAMPLES[action.sample]

    def run(self, action=Action()):
        """Begin at ready pose, approach, regulate force, optionally slide, lift, return."""
        self.reset()
        m = self.m
        finger = action.finger
        self.tip = m.site("tip_" + finger).id
        self.channel = FINGERS.index(finger)
        self.pair = frozenset(
            (m.geom("pad_" + finger).id, m.geom("face_" + action.sample).id)
        )
        self.travel = m.sensor("travel_" + action.sample).adr[0]
        x, y = self.sample_center(action)
        hand = np.array(pose(CODE[finger]))
        self.kin.qpos[:] = initial_q(m, list(ARM_HOME) + list(hand))
        mj.mj_forward(m, self.kin)
        offset = self.kin.site_xpos[self.tip] - self.kin.site_xpos[self.site]
        start_x = x - (0.004 if action.mode == "slide" else 0)
        target = np.array([start_x, y, Z + RADII[finger]]) - offset
        hover = self.ik(target + [0, 0, 0.056])
        yield from self._move(np.r_[hover, hand], 1.05, "approach")
        yield from self._move(
            np.r_[self.ik(target + [0, 0, 0.0008]), hand], 0.52, "lower"
        )
        depth = -0.0008
        last = 0.0
        stages = [("press", 0.52), ("hold", 0.52)]
        if action.mode == "slide":
            stages.append(("slide", 0.8))
        for stage, seconds in stages:
            for i in range(round(seconds / FRAME)):
                # Integral force loop with speed and travel limits. No ground-truth
                # stiffness or friction is passed to the controller.
                goal = action.force
                depth = np.clip(
                    depth + np.clip(0.014 * (goal - last), -0.013, 0.013) * FRAME,
                    -0.001,
                    0.009,
                )
                dx = (i + 1) * FRAME * SLIDE_SPEED if stage == "slide" else 0.0
                self.reference[:7] = self.ik(target + [dx, 0, -depth])
                row = self._tick(stage)
                last = row.normal_N
                yield row
        yield from self._move(np.r_[hover, hand], 0.52, "lift")
        yield from self._move(self.start_ctrl, 0.95, "return")
        yield from self._move(self.start_ctrl, 0.18, "ready")
