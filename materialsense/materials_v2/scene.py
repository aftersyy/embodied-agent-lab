"""New MJCF scenes assembled in memory. The first 7+20 actuators are the frozen Panda/Shadow rig."""

import math
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from build_scene import XML, decoration, element, vec

X0 = 0.505
TOP = 0.112
KEY = -66
TRAY = 0.056
GRIP_Z = TRAY + 0.052
# The mass transducer carries the specimen. The contact insert has separately tared mass.
SCALE = 40000
SKINS = {
    "wood": ".61 .32 .115",
    "plastic": ".11 .62 .72",
    "milk": ".68 .83 .90",
    "metal": ".29 .35 .43",
    "leather": ".52 .21 .115",
    "foam": ".32 .52 .45",
}


def surface(b, s, axis):
    skin = s["skin"]
    kind = s["shape"]
    # All shells are fixed to the weighing carriage. The pad covers the top centre.
    if kind == "cup":
        decoration(b, "cylinder", skin, size=(0.041, 0.030), pos=(0, 0, -0.035))
        decoration(b, "cylinder", "rim", size=(0.042, 0.0016), pos=(0, 0, -0.006))
        decoration(b, "cylinder", "ink", size=(0.040, 0.001), pos=(0, 0, -0.064))
        for i in range(36):
            a = i * math.pi / 18
            decoration(
                b,
                "capsule",
                skin,
                size=0.00165,
                fromto=(
                    0.0405 * math.sin(a),
                    0.0405 * math.cos(a),
                    -0.06,
                    0.0405 * math.sin(a),
                    0.0405 * math.cos(a),
                    -0.010,
                ),
            )
        for a in np.linspace(0, math.pi, 15):
            decoration(
                b,
                "sphere",
                skin,
                size=0.005,
                pos=(0.039 + 0.017 * np.sin(a), 0, -0.033 + 0.021 * np.cos(a)),
            )
    elif kind == "handle":
        decoration(
            b, "capsule", skin, size=0.030, fromto=(-0.037, 0, -0.035, 0.037, 0, -0.035)
        )
        decoration(b, "box", skin, size=(0.031, 0.030, 0.014), pos=(0, 0, -0.019))
        for h in [-1, 1]:
            for i in range(3):
                decoration(
                    b,
                    "cylinder",
                    "rim" if i == 1 else skin,
                    euler=(0, math.pi / 2, 0),
                    size=(0.0315, 0.0015),
                    pos=(h * (0.034 + i * 0.005), 0, -0.035),
                )
        for j in range(10):
            a = 0.12 + 0.28 * j
            for k in range(-4, 4):

                def pt(z):
                    return (
                        0.009 * z,
                        -0.03125 * np.sin(a + math.sin(z * 1.2 + j) * 0.075),
                        -0.035 + 0.03125 * np.cos(a + math.sin(z * 1.2 + j) * 0.075),
                    )

                decoration(
                    b,
                    "capsule",
                    "grain" if skin == "wood" else skin,
                    size=0.00072,
                    fromto=pt(k) + pt(k + 1),
                )
    else:
        decoration(b, "box", skin, size=(0.041, 0.032, 0.014), pos=(0, 0, -0.019))
        decoration(b, "box", "tray", size=(0.045, 0.035, 0.008), pos=(0, 0, -0.040))
        for h in (-1, 1):
            decoration(
                b,
                "capsule",
                skin,
                size=0.014,
                fromto=(h * 0.041, -0.032, -0.019, h * 0.041, 0.032, -0.019),
            )
            decoration(
                b,
                "capsule",
                skin,
                size=0.014,
                fromto=(-0.041, h * 0.032, -0.019, 0.041, h * 0.032, -0.019),
            )
            for k in range(-5, 6):
                decoration(
                    b,
                    "capsule",
                    "thread",
                    size=0.00078,
                    fromto=(
                        k * 0.007 - 0.002,
                        h * 0.036,
                        -0.005,
                        k * 0.007 + 0.002,
                        h * 0.036,
                        -0.005,
                    ),
                )
    # Printed seams indicate orientation, not the physical pitch of the hidden embossing.
    decoration(b, "box", "ink", pos=(0, 0, -0.0045), size=(0.028, 0.028, 0.001))


def inspection(world, s, site):
    x = X0 + s["x"] / 1000
    b = element(world, "body", name="scale" + site, pos=(x, 0, TOP))
    element(
        b,
        "joint",
        name="scale" + site,
        type="slide",
        axis="0 0 1",
        stiffness=SCALE,
        damping=185,
    )
    element(
        b,
        "inertial",
        pos=(0, 0, -0.03),
        mass=s["m"] / 1000,
        diaginertia=".0001 .0001 .0001",
    )
    surface(b, s, s["axis"])
    p = element(b, "body", name="insert" + site, gravcomp=1)
    element(
        p,
        "joint",
        name="sink" + site,
        type="slide",
        axis="0 0 1",
        stiffness=1000,
        damping=10,
    )
    element(
        p, "inertial", pos="0 0 -.002", mass=".035", diaginertia=".00001 .00001 .00001"
    )
    prop = dict(
        mass=0,
        priority=3,
        solref=".002 1",
        solimp=".95 .99 .0002",
        condim=3,
        friction=".14 .001 .0001",
        group=4,
    )
    element(
        p,
        "geom",
        name="plate" + site,
        type="box",
        size=".026 .026 .002",
        pos="0 0 -.00265",
        **prop,
    )
    decoration(p, "box", "slate", size=(0.026, 0.026, 0.0015), pos=(0, 0, -0.0015))

    def pt(i, t, z):
        return (i, t, z) if s["axis"] == "X" else (t, i, z)

    for i in range(-24, 25, 2):
        decoration(
            p,
            "capsule",
            "seam",
            size=0.00022,
            fromto=pt(i / 1000, -0.025, 0) + pt(i / 1000, 0.025, 0),
        )
    for i in range(-4, 5):
        x0 = i * s["p"] / 1000
        if abs(x0) > 0.025:
            continue
        element(
            p,
            "geom",
            type="capsule",
            size=0.00065,
            fromto=pt(x0, -0.025, -0.00065) + pt(x0, 0.025, -0.00065),
            **prop,
        )
    button = element(
        world, "body", name="key" + site, pos=(x, KEY / 1000, TOP), gravcomp=1
    )
    element(
        button,
        "joint",
        name="switch" + site,
        type="slide",
        axis="0 0 1",
        stiffness=1000,
        damping=12,
    )
    decoration(
        world,
        "box",
        "ink",
        pos=(x, KEY / 1000, TOP - 0.036),
        size=(0.021, 0.013, 0.032),
    )
    element(
        button,
        "geom",
        name="button" + site,
        type="box",
        size=".019 .011 .003",
        pos="0 0 -.003",
        material="cyan",
        **{**prop, "group": 1, "mass": 0.035},
    )
    for i in [-1, 0, 1]:
        decoration(
            button,
            "box",
            "paper",
            pos=(0, i * 0.003, 0.0001),
            size=(0.008 - 0.002 * abs(i), 0.0004, 0.0001),
        )


def transport(world, s, goal):
    # The object is a free body for the entire run. Floor contact provides the tare.
    x, y = goal
    element(
        world,
        "geom",
        name="table2",
        type="box",
        pos=(X0, 0, TRAY - 0.008),
        size=".187 .14 .008",
        material="tray",
        solref=".003 1",
        friction=".75 .001 .0001",
    )
    for xx, yy, color in [(X0, 0, "rim"), (X0 + x / 1000, y / 1000, "cyan")]:
        for h in (-1, 1):
            decoration(
                world,
                "box",
                color,
                size=(0.036, 0.001, 0.0001),
                pos=(xx, yy + h * 0.035, TRAY + 0.0001),
            )
            decoration(
                world,
                "box",
                color,
                size=(0.001, 0.036, 0.0001),
                pos=(xx + h * 0.035, yy, TRAY + 0.0001),
            )
    b = element(world, "body", name="parcel", pos=(X0, 0, TRAY + 0.0132))
    element(b, "freejoint", name="free")
    kg = s["m"] * 0.001
    element(
        b,
        "inertial",
        pos=(0, 0, 0.010),
        mass=kg,
        diaginertia=vec([kg * 0.00063, kg * 0.00063, kg * 0.00043]),
    )
    element(
        b,
        "geom",
        name="sole",
        type="box",
        size=".025 .025 .013",
        material=s["skin"],
        solimp=".97 .995 .0003",
        solref=".003 1",
    )
    element(
        b,
        "geom",
        name="handle",
        type="box",
        pos="0 0 .030",
        size=".012 .018 .017",
        material=s["skin"],
        friction=f"{s['mu']} .004 .0001",
        priority=4,
        condim="4",
        solref=".0025 1",
        solimp=".95 .99 .0004",
    )
    # Raised physical ribs on top. The side walls remain flat at the pinch band.
    for j in range(-15, 16, 5):
        element(
            b,
            "geom",
            type="capsule",
            size=0.0008,
            fromto=(-0.011, j / 1000, 0.047, 0.011, j / 1000, 0.047),
            material="thread",
            mass=0,
        )
    for j in range(-2, 3):
        decoration(
            b,
            "capsule",
            "rim",
            size=0.0009,
            fromto=(j * 0.009, -0.025, 0.012, j * 0.009, 0.025, 0.012),
        )


def build(c):
    root = ET.parse(XML).getroot()
    root.remove(root.find("keyframe"))
    assets = root.find("asset")
    for mesh in assets.findall("mesh"):
        mesh.set("file", str(XML.parent / mesh.get("file")))
    for name, rgb in {
        **SKINS,
        "grain": ".33 .14 .055",
        "thread": ".925 .72 .39",
        "slate": ".17 .21 .25",
        "seam": ".52 .59 .64",
    }.items():
        element(
            assets,
            "material",
            name=name,
            rgba=rgb + " 1",
            shininess=".39",
            specular=".52" if name in ("milk", "metal") else ".16",
        )
    world = root.find("worldbody")
    start = False
    for a in list(world):
        if a.get("name") == "fixture":
            start = True
        if start and a.tag != "light":
            world.remove(a)
    sn = root.find("sensor")
    for a in list(sn):
        if a.tag != "touch":
            sn.remove(a)
    root.find("option").attrib.update(timestep=".001", impratio="8", iterations="50")
    root.find("visual/quality").attrib.update(offsamples="2", shadowsize="1024")
    if c["family"] == "D7":
        transport(world, c["objects"]["A"], c["goal"])
    else:
        decoration(world, "box", "tray", size=(0.174, 0.106, 0.019), pos=(X0, 0, 0.02))
        for site, s in c["objects"].items():
            inspection(world, s, site)
    return mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
