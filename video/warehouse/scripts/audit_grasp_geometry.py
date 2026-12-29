"""Read-only CAD/URDF and existing Blender grasp geometry audit.

Run in Blender with --background --python this_file. This opens the warehouse
project without saving it and writes only new_target/data/gripper_geometry_audit.json.
All lengths are metres; contact geometry is CAD-derived, while the aperture
normalization and the workbench frame are the existing reconstruction estimates.
"""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

BASE = Path(__file__).resolve().parents[1]
SOURCE = BASE / "warehouse/scene_replay_warehouse.blend"
ROBOT = BASE.parent / "原始视频/gino_mujoco-master@f41b68dc149/robot"
DEST = BASE / "new_target/data/gripper_geometry_audit.json"


def transform(origin):
    attrs = origin.attrib if origin is not None else {}
    matrix = Euler([float(v) for v in attrs.get("rpy", "0 0 0").split()], "XYZ").to_matrix().to_4x4()
    matrix.translation = [float(v) for v in attrs.get("xyz", "0 0 0").split()]
    return matrix


def bounds(vertices):
    return [[min(v[i] for v in vertices) for i in range(3)],
            [max(v[i] for v in vertices) for i in range(3)]]


def rows(matrix):
    return [list(r) for r in matrix]


def linkage(joints, normalized):
    drive = -.91 * (1. - normalized)
    poses = {"base": Matrix.Identity(4)}
    pending = list(joints)
    while pending:
        for joint in pending.copy():
            parent = joint.find("parent").get("link")
            if parent not in poses:
                continue
            q = drive if joint.get("name") == "Left_1_Joint" else 0.
            mimic = joint.find("mimic")
            if mimic is not None:
                q = drive * float(mimic.get("multiplier", "1")) + float(mimic.get("offset", "0"))
            local = transform(joint.find("origin"))
            if joint.get("type") == "revolute":
                axis = Vector([float(v) for v in joint.find("axis").get("xyz").split()])
                local = local @ Quaternion(axis, q).to_matrix().to_4x4()
            poses[joint.find("child").get("link")] = poses[parent] @ local
            pending.remove(joint)
    return poses


def contact_patch(obj):
    # Both support meshes use a local -X inward contact face. Select the largest
    # coplanar group facing -X, avoiding tiny screw-hole faces and rounded edges.
    groups = defaultdict(list)
    for polygon in obj.data.polygons:
        if polygon.normal.x < -.99999:
            x = sum(obj.data.vertices[i].co.x for i in polygon.vertices) / len(polygon.vertices)
            groups[round(x, 6)].append(polygon)
    key, polygons = max(groups.items(), key=lambda item: sum(p.area for p in item[1]))
    ids = sorted({i for p in polygons for i in p.vertices})
    vertices = [obj.data.vertices[i].co.copy() for i in ids]
    bb = bounds(vertices)
    center = Vector([(bb[0][i] + bb[1][i]) / 2 for i in range(3)])
    area = sum(p.area for p in polygons)
    centroid = sum((p.center * p.area for p in polygons), Vector()) / area
    return {"object": obj.name, "vertices": vertices, "local_bounds": bb,
            "local_bounds_center": center, "local_area_centroid": centroid,
            "local_normal": Vector((-1, 0, 0)), "plane_x": key,
            "area": area, "triangle_count": len(polygons)}


def pad_record(patch, matrix, full_vertices):
    vs = [matrix @ v for v in patch["vertices"]]
    all_vs = [matrix @ v for v in full_vertices]
    normal = (matrix.to_3x3() @ patch["local_normal"]).normalized()
    return {"center_m": list(matrix @ patch["local_bounds_center"]),
            "area_centroid_m": list(matrix @ patch["local_area_centroid"]),
            "inward_normal": list(normal), "contact_plane_bounds_m": bounds(vs),
            "support_mesh_bounds_m": bounds(all_vs),
            "contact_plane_area_m2": patch["area"],
            "contact_plane_triangle_count": patch["triangle_count"]}


def ideal_plane_opening(normalized):
    angle = .91 * (1. - normalized)
    return 2. * (.030141 + .040359 * math.cos(angle) - .037365 * math.sin(angle) - .0255)


def normalized_for_plane_opening(width):
    lo, hi = 0., 1.
    for _ in range(60):
        mid = (lo + hi) / 2
        if ideal_plane_opening(mid) < width:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def main():
    source_hash_before = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    scene = bpy.context.scene
    config = json.loads((BASE / "data/scene_config.json").read_text())
    trajectory = json.loads((BASE / "data/trajectory.json").read_text())
    joints = list(ET.parse(ROBOT / "ctag2f90d_gripper.urdf").getroot().findall("joint"))
    meshes, patches, vertices = {}, {}, {}
    for side in ("Left", "Right"):
        name = "right_gripper_" + side + "_Support_Link_visual"
        meshes[side] = bpy.data.objects[name]
        patches[side] = contact_patch(meshes[side])
        vertices[side] = [v.co.copy() for v in meshes[side].data.vertices]
    samples = []
    for n in (1., .8, .6, .4, normalized_for_plane_opening(.0603)):
        matrices = linkage(joints, n)
        pads = {side: pad_record(patches[side], matrices[side + "_Support_Link"] @ meshes[side].matrix_basis, vertices[side])
                for side in ("Left", "Right")}
        lp, rp = pads["Left"], pads["Right"]
        samples.append({"normalized_aperture": n, "drive_angle_rad": -.91 * (1.-n),
                        "pads_in_right_end_effector_frame": pads,
                        "main_plane_opening_m": lp["center_m"][0]-rp["center_m"][0],
                        "minimum_mesh_x_opening_m": lp["support_mesh_bounds_m"][0][0]-rp["support_mesh_bounds_m"][1][0],
                        "main_plane_midpoint_m": [(lp["center_m"][i]+rp["center_m"][i])/2 for i in range(3)]})

    work = bpy.data.objects["workbench frame estimated from box rim"].matrix_world.copy()
    work_inv = work.inverted()
    floor_z = config["scene"]["bin_center"][2] + .008
    frames = []
    all_frame_check = []
    for f in trajectory["frames"]:
        scene.frame_set(f["blender_frame"])
        bpy.context.view_layer.update()
        root = bpy.data.objects["right_end_effector_link"].matrix_world.copy()
        matrices = linkage(joints, f["gripper"][1])
        # Check independent URDF evaluation against actual animated support meshes.
        for side in ("Left", "Right"):
            expected = root @ matrices[side + "_Support_Link"] @ meshes[side].matrix_basis
            observed = meshes[side].matrix_world
            all_frame_check.append(max(abs(expected[r][c]-observed[r][c]) for r in range(4) for c in range(4)))
        if f["frame_index"] not in (35, 40, 45, 50, 60):
            continue
        flange = work_inv @ root
        pad_records = {side: pad_record(patches[side], work_inv @ meshes[side].matrix_world, vertices[side])
                       for side in ("Left", "Right")}
        approaches = flange.to_3x3() @ Vector((0, 0, 1))
        minimum_z = min(p["support_mesh_bounds_m"][0][2] for p in pad_records.values())
        frames.append({"frame_index": f["frame_index"], "blender_frame": f["blender_frame"],
                       "normalized_aperture": f["gripper"][1],
                       "T_workbench_from_right_end_effector": rows(flange),
                       "flange_position_m": list(flange.translation),
                       "flange_xyz_euler_rad": list(flange.to_euler("XYZ")),
                       "closing_axis_X_in_workbench": list(flange.to_3x3() @ Vector((1, 0, 0))),
                       "pad_width_axis_Y_in_workbench": list(flange.to_3x3() @ Vector((0, 1, 0))),
                       "approach_axis_Z_in_workbench": list(approaches),
                       "angle_from_vertical_down_deg": math.degrees(math.acos(max(-1.,min(1.,-approaches.z)))),
                       "flange_height_above_table_m": flange.translation.z-config["scene"]["table_z"],
                       "pads_in_workbench_frame": pad_records,
                       "minimum_support_mesh_z_m": minimum_z,
                       "minimum_support_mesh_height_above_bin_floor_m": minimum_z-floor_z})

    suggestions = []
    for width in (.055, .06, .065):
        suggestions.append({"box_width_across_gripper_x_m": width,
                            "normalization_for_main_planes_at_box_faces": normalized_for_plane_opening(width),
                            "normalization_for_serration_tip_contact": normalized_for_plane_opening(width + .0003)})
    report = {
        "sources": {"blend": str(SOURCE.relative_to(BASE)), "blend_sha256": source_hash_before,
                    "urdf": str((ROBOT/"ctag2f90d_gripper.urdf").relative_to(BASE.parent)),
                    "urdf_sha256": hashlib.sha256((ROBOT/"ctag2f90d_gripper.urdf").read_bytes()).hexdigest()},
        "coordinate_convention": "right_end_effector_link; column vectors; metres; +X jaw separation; +Y pad width; +Z flange-to-fingertips",
        "evidence_status": {"measured_in_source_assets": "CAD mesh coordinates and URDF joint origins/axes/mimic relationships",
                            "model_assumptions": ["normalized aperture n -> drive angle -0.91(1-n) was inferred in the existing reconstruction, not hardware-calibrated",
                                                  "workbench placement and bin dimensions are fitted scene estimates",
                                                  "new box dimensions/pose are design choices and are not original measured data"]},
        "contact_patch_method": "Largest triangulated coplanar face group with local normal -X on each Support_Link mesh. Center uses patch bounding box; weighted area centroid is also provided. Fine serrations project 0.15 mm inward of each principal plane.",
        "analytic_idealized_model": {
            "angle_rad": "a=0.91*(1-n)",
            "main_plane_opening_m": "2*(0.030141+0.040359*cos(a)-0.037365*sin(a)-0.0255)",
            "minimum_mesh_opening_m": "main_plane_opening_m-0.00030 (nominal serration envelope)",
            "pad_center_z_m": "0.10415+0.040359*sin(a)+0.037365*cos(a)+0.04375",
            "pad_z_interval_m": "[pad_center_z-0.01975, pad_center_z+0.01975]",
            "pad_y_width_m": .023,
            "normal_invariance": "The 1:-1 mimic cancels finger rotation. Contact planes stay parallel throughout the drive sweep.",
            "precision_note": "Analytic symmetry ignores URDF rounded RPY constants 1.5708 and 3.1416; mesh-based matrices retain them."},
        "aperture_samples": samples,
        "original_pose_samples": frames,
        "urdf_vs_existing_blender_all_115_frames_max_matrix_abs_error": max(all_frame_check),
        "new_box_options": suggestions,
        "recommended_pose": {"box_dims_in_grasp_axes_m": [.06, .09, .06],
                             "box_initial_center_in_workbench_m": [.65, 0., floor_z+.03],
                             "bin_floor_z_m": floor_z,
                             "box_bottom_contact": "bin interior floor",
                             "gripper_approach": "Local +Z vertical down in workbench; +X across 60 mm box width; +Y along 90 mm box length.",
                             "contact_normalized_aperture": normalized_for_plane_opening(.0603),
                             "contact_center_offset_along_approach_m": samples[-1]["main_plane_midpoint_m"][2],
                             "finger_floor_clearance_if_pad_center_matches_box_center_m": .03-.01975,
                             "designed_clearance_status": "Geometric estimate; re-check actual transformed CAD mesh, bin rim and trajectory after IK."},
        "risks": ["Open gripper pads move about 11.36 mm farther along +Z when closing from n=1 to a nominal 60 mm serration-tip contact; compensate flange motion if preserving contact height.",
                  "The original flange trajectory is oblique to workbench; a new upright box should use a re-targeted downward approach and correct linkage motion rather than simply swapping mesh assets.",
                  "Use the actual CAD envelope, not only the principal contact plane, to avoid 0.15 mm penetration by pad serrations on either side.",
                  "The 90 mm open pad gap does not include outer finger thickness/linkages; clear the full finger envelope over the 180 mm-high bin rim before descending.",
                  "A centered 60 mm-high object leaves only 10.25 mm geometric fingertip clearance to the bin floor at center-height contact; descending too far or tilting can remove that clearance.",
                  "All measurements here are kinematic geometry. Friction, mass, contact forces and dynamic grasp stability are not established by this audit."],
        "read_only_source_unchanged": hashlib.sha256(SOURCE.read_bytes()).hexdigest()==source_hash_before,
    }
    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print("GEOMETRY_AUDIT_WRITTEN", str(DEST), flush=True)
    print(json.dumps({"aperture_samples":[{k:v for k,v in row.items() if k!="pads_in_right_end_effector_frame"} for row in samples],
                      "pose_samples":[{k:v for k,v in row.items() if k in ("frame_index", "normalized_aperture", "flange_position_m", "angle_from_vertical_down_deg", "minimum_support_mesh_height_above_bin_floor_m")} for row in frames],
                      "original_animation_agreement": max(all_frame_check)}, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
