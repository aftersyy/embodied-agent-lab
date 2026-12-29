"""Assemble the local MJCF from unmodified Menagerie assets (see models/REVISION)."""

from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

HERE = Path(__file__).resolve().parent
XML = HERE / "bench.xml"
Z = 0.080
PADS = {"ff": "index", "mf": "middle", "rf": "ring", "lf": "little", "th": "thumb"}
RADII = {name: (0.011 if name == "thumb" else 0.0095) for name in PADS.values()}
SAMPLES = dict(
    zip("ABCDEF", [(x, y) for y in (-0.062, 0.062) for x in (0.385, 0.505, 0.625)])
)
STANDARDS = [
    (500, 0.25),
    (1000, 0.70),
    (2000, 0.25),
    (500, 0.70),
    (1000, 0.25),
    (2000, 0.70),
]
ARM_HOME = [0, -0.4, 0, -2.2, 0, 1.8, np.pi / 4]


def vec(v):
    return " ".join(f"{x:.9g}" for x in v)


def pose(extended="ff"):
    """Targets (in rad) for the wrist and hand's 20 actuators."""
    if extended == "th":
        return (
            [-0.25, 0, 0, 0.05, 0, 0.49, 0.1] + [0, 1.36, 1.8] * 3 + [0, 0, 1.10, 1.8]
        )
    a = [0.0, 0.0, 0.10, 0.24, 0.0, -0.18, 0.38]
    for f in ("ff", "mf", "rf", "lf"):
        if f == "lf":
            a += [0.0]
        curl = 0.0 if f == extended or extended == "all" else 1.0
        a.extend([0.0, 0.70 * curl, 1.13 * curl])
    return a


def initial_q(model, controls):
    q = np.zeros(model.nq)
    for i, u in enumerate(controls):
        j = model.actuator_trnid[i, 0]
        if model.actuator_trntype[i] == mj.mjtTrn.mjTRN_JOINT:
            q[model.jnt_qposadr[j]] = u
        else:
            for k in (1, 2):
                q[model.joint(model.tendon(j).name[:-1] + str(k)).qposadr[0]] = u / 2
    return q


def element(p, tag, **attrs):
    return ET.SubElement(
        p,
        tag,
        {
            k: vec(v) if isinstance(v, (tuple, list)) else str(v)
            for k, v in attrs.items()
        },
    )


def decoration(p, shape, mat, **attrs):
    return element(
        p,
        "geom",
        type=shape,
        material=mat,
        contype=0,
        conaffinity=0,
        group=1,
        mass=0,
        **attrs,
    )


def parts(folder, name):
    root = ET.parse(HERE / "models" / folder / name).getroot()
    for mesh in root.findall("asset/mesh"):
        file = mesh.get("file")
        mesh.set("file", f"models/{folder}/assets/{file}")
    return root


def build():
    a = parts("franka_emika_panda", "panda_nohand.xml")
    h = parts("shadow_hand", "right_hand.xml")
    a.set("model", "Panda + Shadow Hand | tactile workbench")
    a.find("compiler").attrib.pop("meshdir")
    a.find("option").attrib.update(
        timestep="0.001", cone="elliptic", impratio="2.5", iterations="40"
    )
    a.remove(a.find("keyframe"))
    assets = a.find("asset")
    world = a.find("worldbody")
    for key in ["default", "asset"]:
        a.find(key).extend(h.find(key))
    a.append(h.find("tendon"))
    a.find("contact").extend(
        [c for c in h.find("contact") if "rh_forearm" not in c.attrib.values()]
    )
    act = a.find("actuator")
    act.extend(h.find("actuator"))
    assets.find("material[@name='black']").set("rgba", ".245 .28 .315 1")
    for mesh in list(assets.findall("mesh")):
        if "forearm" in mesh.get("file"):
            assets.remove(mesh)
    # Attach at the wrist, without the 3 kg Shadow forearm. Software model only.
    mount = a.find(".//body[@name='attachment']")
    wrist = h.find(".//body[@name='rh_wrist']")
    wrist.attrib.update(pos="0 0 .042", quat="0 0 0 1", childclass="right_hand")
    mount.append(wrist)
    for body in world.iter("body"):
        body.set("gravcomp", "1")
    # Tune a position-controlled bench setup. Keep all four coupled finger tendons.
    for i, servo in enumerate(act):
        if i < 7:
            kp = [4500, 4500, 3500, 3500, 2000, 2000, 2000][i]
            kv = [175, 200, 120, 120, 52, 46, 42][i]
            servo.set("biasprm", f"0 {-kp} {-kv}")
        else:
            cls = servo.get("class")
            kp, kv = {
                "wrist_y": (100, 2.2),
                "wrist_x": (100, 2.2),
                "middle_distal": (7, 0.08),
            }.get(cls, (14, 0.14))
            servo.set("kp", str(kp))
            servo.set("kv", str(kv))
    for j in wrist.iter("joint"):
        j.set("frictionloss", "0")
        if j.get("class") == "middle_distal":
            j.set("stiffness", ".12")
    colors = {
        "ink": ".116 .154 .204",
        "cyan": ".10 .74 .73",
        "rim": ".54 .61 .67",
        "tray": ".18 .239 .30",
        "top": ".57 .63 .69",
        "plinth": ".36 .415 .48",
        "tile": ".776 .493 .272",
        "paper": ".90 .95 .97",
        "ground": ".34 .405 .47",
    }
    for name, rgb in colors.items():
        element(
            assets,
            "material",
            name=name,
            rgba=rgb + " 1",
            specular=".22",
            shininess=".34",
        )
    for z, r, d, mat in [
        (0.006, 0.041, 0.006, "ink"),
        (0.013, 0.040, 0.0015, "cyan"),
        (0.018, 0.033, 0.004, "rim"),
        (0.025, 0.021, 0.004, "ink"),
    ]:
        decoration(mount, "cylinder", mat, pos=(0, 0, z), size=(r, d))
    for x in (-0.018, 0.018):
        decoration(mount, "box", "ink", pos=(x, 0, 0.034), size=(0.006, 0.012, 0.012))
    sensors = element(a, "sensor")
    for code, name in PADS.items():
        distal = wrist.find(f".//body[@name='rh_{code}distal']")
        center = (0, 0, 0.026 if code != "th" else 0.029)
        r = RADII[name]
        # Rounded fingertip caps extend past the original mesh. Their forces are solved by MuJoCo.
        element(
            distal,
            "geom",
            name=f"pad_{name}",
            type="sphere",
            pos=center,
            size=r,
            material="cyan",
            friction=".2 .001 .0001",
            mass=0,
        )
        element(
            distal,
            "site",
            name=f"tip_{name}",
            size=r + 0.001,
            pos=center,
            group=4,
            rgba="0 0 0 0",
        )
        element(sensors, "touch", name=f"touch_{name}", site=f"tip_{name}")
    # Table at z=0, shallow recessed sample bed and identity markers.
    element(
        world,
        "geom",
        name="floor",
        type="plane",
        pos="0 0 -.78",
        size="0 0 .1",
        material="ground",
    )
    element(
        world,
        "geom",
        name="worktop",
        type="box",
        pos=".277 0 -.018",
        size=".56 .395 .018",
        material="top",
    )
    decoration(world, "box", "ink", pos=(0.277, 0, -0.049), size=(0.555, 0.391, 0.014))
    for x in (-0.21, 0.76):
        for y in (-0.33, 0.33):
            decoration(
                world, "box", "plinth", pos=(x, y, -0.415), size=(0.034, 0.034, 0.36)
            )
    for x in (-0.23, 0.039, 0.309, 0.579, 0.786):
        for y in (-0.366, 0.366):
            decoration(
                world, "cylinder", "plinth", pos=(x, y, 0.0001), size=(0.004, 0.0005)
            )
    decoration(world, "cylinder", "ink", pos=(0, 0, 0.002), size=(0.110, 0.002))
    for angle in np.arange(0, np.pi * 2, np.pi * 0.25):
        decoration(
            world,
            "cylinder",
            "rim",
            pos=(0.101 * np.cos(angle), 0.101 * np.sin(angle), 0.0041),
            size=(0.003, 0.0006),
        )
    element(
        world,
        "geom",
        name="fixture",
        type="box",
        pos=".505 0 .019",
        size=".202 .143 .019",
        material="ink",
    )
    decoration(world, "box", "rim", pos=(0.505, 0, 0.039), size=(0.200, 0.141, 0.0014))
    for x in (0.315, 0.695):
        for y in (-0.130, 0.130):
            decoration(
                world, "cylinder", "ink", pos=(x, y, 0.041), size=(0.004, 0.0013)
            )
    lettering = {
        "A": "abcefg",
        "B": "cdefg",
        "C": "adef",
        "D": "bcdeg",
        "E": "adefg",
        "F": "aefg",
    }
    for i, (key, (x, y)) in enumerate(SAMPLES.items()):
        k, mu = STANDARDS[i]
        element(
            world,
            "geom",
            name="seat_" + key,
            type="box",
            pos=(x, y - 0.006, 0.046),
            size=(0.057, 0.056, 0.005),
            material="tray",
        )
        # A fixed pedestal and a telescoping collar show the travel zone.
        # Both are visual only. The slide joint supplies all restoring force.
        decoration(
            world, "box", "plinth", pos=(x, y, 0.055), size=(0.047, 0.036, 0.004)
        )
        decoration(world, "box", "ink", pos=(x, y, 0.060), size=(0.045, 0.034, 0.003))
        # Raised lettering on the fixed front strip, in world X/Y.
        for letter in lettering[key]:
            x0, y0, x1, y1 = {
                "a": (-1, 2, 1, 2),
                "b": (1, 2, 1, 0),
                "c": (1, 0, 1, -2),
                "d": (1, -2, -1, -2),
                "e": (-1, -2, -1, 0),
                "f": (-1, 0, -1, 2),
                "g": (-1, 0, 1, 0),
            }[letter]

            def point(dx, dy, x=x, y=y):
                return (x + dx * 0.0026, y - 0.052 + dy * 0.0025, 0.0513)

            decoration(
                world,
                "capsule",
                "paper",
                fromto=point(x0, y0) + point(x1, y1),
                size=0.00072,
            )
        tile = element(
            world, "body", name="sample_" + key, pos=(x, y, Z - 0.009), gravcomp=1
        )
        decoration(tile, "box", "rim", pos=(0, 0, -0.013), size=(0.042, 0.031, 0.0045))
        element(
            tile,
            "joint",
            name="travel_" + key,
            type="slide",
            axis="0 0 1",
            range="-.009 .003",
            stiffness=k,
            damping=12,
        )
        element(
            tile,
            "geom",
            name="face_" + key,
            type="box",
            size=".052 .041 .009",
            mass=".04",
            material="tile",
            priority=2,
            condim=3,
            friction=f"{mu} .001 .0001",
            solref=".005 1",
            solimp=".91 .99 .001",
        )
        element(sensors, "jointpos", name="travel_" + key, joint="travel_" + key)
    element(a, "statistic", center=".30 0 .30", extent="1.23")
    visual = element(a, "visual")
    element(
        visual, "global", azimuth="115", elevation="-24", offwidth=1600, offheight=1000
    )
    element(visual, "quality", shadowsize=2048, offsamples=4)
    element(visual, "map", znear=0.008, zfar=12, shadowscale=1.1)
    element(
        visual,
        "headlight",
        ambient=".32 .34 .37",
        diffuse=".35 .34 .33",
        specular=".12 .12 .12",
    )
    element(
        assets,
        "texture",
        type="skybox",
        builtin="gradient",
        rgb1=".26 .34 .42",
        rgb2=".385 .453 .52",
        width=256,
        height=1536,
    )
    element(
        world,
        "light",
        pos="-.55 -.62 1.9",
        dir=".42 .35 -1",
        directional="true",
        diffuse=".41 .41 .40",
        specular=".22 .22 .22",
    )
    element(
        world,
        "light",
        pos=".6 .55 1.4",
        dir="-.1 -.45 -1",
        directional="true",
        diffuse=".24 .27 .30",
        castshadow="false",
    )
    ET.indent(a)
    ET.ElementTree(a).write(XML)
    m = mj.MjModel.from_xml_path(str(XML))
    controls = ARM_HOME + pose()
    element(
        element(a, "keyframe"),
        "key",
        name="ready",
        qpos=vec(initial_q(m, controls)),
        ctrl=vec(controls),
    )
    ET.indent(a)
    ET.ElementTree(a).write(XML)


if __name__ == "__main__":
    build()
    m = mj.MjModel.from_xml_path(str(XML))
    print(XML, m.nq, m.nu, m.nsensor)
