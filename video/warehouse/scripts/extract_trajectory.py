"""Read original episode without modification; export observation-driven replay data.

Run with sim_rgb_blender/.venv/bin/python sim_rgb_blender/scripts/extract_trajectory.py.
All transforms use column vectors, metres and radians. A link world matrix maps
link-local coordinates to the zero-body-joint URDF world frame.
"""
from pathlib import Path
import hashlib
import json
import xml.etree.ElementTree as ET
import numpy as np
import pyarrow.parquet as pq
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "sim_rgb_blender/data"
SOURCE = ROOT / "原始视频/episode_000000.parquet"
URDF = ROOT / "原始视频/gino_mujoco-master@f41b68dc149/robot/gino_v1_1.urdf"
INFO = ROOT / "原始视频/meta/info.json"


def matrix(xyz=(0, 0, 0), rpy=(0, 0, 0)):
    t = np.eye(4)
    t[:3, :3] = Rotation.from_euler("xyz", rpy).as_matrix()
    t[:3, 3] = xyz
    return t


def parse_urdf(path=URDF):
    urdf = ET.parse(path).getroot()
    records = []
    for joint in urdf.findall("joint"):
        origin = joint.find("origin")
        attr = origin.attrib if origin is not None else {}
        xyz = np.fromstring(attr.get("xyz", "0 0 0"), sep=" ")
        rpy = np.fromstring(attr.get("rpy", "0 0 0"), sep=" ")
        axis = joint.find("axis")
        axis = np.fromstring(axis.get("xyz", "0 0 1"), sep=" ") if axis is not None else np.array([0., 0., 1.])
        records.append({"name": joint.get("name"), "type": joint.get("type"),
                        "parent": joint.find("parent").get("link"),
                        "child": joint.find("child").get("link"),
                        "origin": matrix(xyz, rpy), "axis": axis,
                        "limit": joint.find("limit").attrib if joint.find("limit") is not None else {}})
    return records


def fk(records, angles):
    result = {"world": np.eye(4)}
    pending = records.copy()
    while pending:
        progress = False
        for j in pending.copy():
            if j["parent"] not in result:
                continue
            rot = np.eye(4)
            if j["type"] in ("revolute", "continuous"):
                rot[:3, :3] = Rotation.from_rotvec(j["axis"] * angles.get(j["name"], 0.)).as_matrix()
            elif j["type"] == "prismatic":
                rot[:3, 3] = j["axis"] * angles.get(j["name"], 0.)
            result[j["child"]] = result[j["parent"]] @ j["origin"] @ rot
            pending.remove(j)
            progress = True
        if not progress:
            raise ValueError("URDF has disconnected links")
    return result


def rigid_fit(source, target):
    xs, ys = source.mean(0), target.mean(0)
    u, s, vt = np.linalg.svd((source - xs).T @ (target - ys))
    r = vt.T @ np.diag([1, 1, np.linalg.det(vt.T @ u.T)]) @ u.T
    t = ys - r @ xs
    e = (source @ r.T + t) - target
    return r, t, np.linalg.norm(e, axis=1)


def load_arrays():
    return {k: np.asarray(v) for k, v in pq.read_table(SOURCE).to_pydict().items()}


def main():
    arrays = load_arrays()
    joints = arrays["observation.state.joint"]
    end = arrays["observation.state.end"]
    names = [f"{side}_joint{i}" for side in ("left", "right") for i in range(1, 8)]
    records = parse_urdf()
    frames = [fk(records, dict(zip(names, q))) for q in joints]
    info = json.loads(INFO.read_text())
    torso_frames = [{name: np.linalg.inv(f["bodyj4_Link"]) @ value for name, value in f.items()} for f in frames]
    errors = {}
    for side, offset in (("left", 0), ("right", 6)):
        mats = np.array([f[f"{side}_end_effector_link"] for f in torso_frames])
        target = end[:, offset:offset+3]
        p_error = np.linalg.norm(mats[:, :3, 3] - target, axis=1)
        observed_rotation = Rotation.from_euler("xyz", end[:, offset+3:offset+6])
        r_error = (observed_rotation.inv() * Rotation.from_matrix(mats[:, :3, :3])).magnitude()
        errors[side] = {"position_max_m": float(p_error.max()),
                        "position_rms_m": float(np.sqrt(np.mean(p_error**2))),
                        "orientation_max_rad": float(r_error.max()),
                        "orientation_rms_rad": float(np.sqrt(np.mean(r_error**2)))}
    mapping = [{"column_index": i, "feature_name": info["features"]["observation.state.joint"]["names"][i],
                "urdf_joint": n, "multiplier": 1, "offset_rad": 0.0} for i, n in enumerate(names)]
    output_frames = []
    for i, f in enumerate(torso_frames):
        output_frames.append({
            "frame_index": int(arrays["frame_index"][i]),
            "blender_frame": int(arrays["frame_index"][i])+1,
            "timestamp": float(arrays["timestamp"][i]),
            "timestamp_nominal": float(i / info["fps"]),
            "joints": joints[i].tolist(),
            "joints_by_name": dict(zip(names, joints[i].tolist())),
            "gripper": arrays["observation.gripper_position"][i].tolist(),
            "end": end[i].tolist(),
            "end_left": end[i, :6].tolist(),
            "end_right": end[i, 6:].tolist(),
            "link_poses_torso": {name: m.tolist() for name, m in f.items()},
        })
    joint_records = {j["name"]: j for j in records}
    violations = []
    for i, n in enumerate(names):
        lim = joint_records[n]["limit"]
        count = int(np.sum((joints[:, i] < float(lim["lower"])) | (joints[:, i] > float(lim["upper"]))))
        if count:
            violations.append({"joint": n, "frames": count})
    obs_combined = np.column_stack([joints[:, :7], arrays["observation.gripper_position"][:, 0], joints[:, 7:], arrays["observation.gripper_position"][:, 1]])
    action_shift_error = float(np.max(np.abs(arrays["actions"][:-1] - obs_combined[1:])))
    ts_error = arrays["timestamp"] - arrays["frame_index"] / info["fps"]
    gripper_change = np.flatnonzero(np.any(np.diff(arrays["observation.gripper_position"], axis=0) != 0, axis=1)) + 1
    audit = {
        "source_parquet": str(SOURCE.relative_to(ROOT)),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "source_urdf": str(URDF.relative_to(ROOT)),
        "source_urdf_sha256": hashlib.sha256(URDF.read_bytes()).hexdigest(),
        "frame_count": len(joints), "frame_indices": [int(arrays["frame_index"][0]), int(arrays["frame_index"][-1])],
        "fps": float(info["fps"]), "encoded_duration_s": len(joints) / info["fps"],
        "last_frame_timestamp_s": float(arrays["timestamp"][-1]),
        "consecutive_frame_indices": bool(np.array_equal(arrays["frame_index"], np.arange(len(joints)))),
        "timestamp_max_error_vs_frame_index_over_fps_s": float(np.max(np.abs(ts_error))),
        "all_values_finite": bool(all(np.isfinite(v).all() for v in arrays.values())),
        "joint_unit": "radian", "joint_mapping": mapping,
        "joint_ranges_rad": {n: [float(joints[:, i].min()), float(joints[:, i].max())] for i, n in enumerate(names)},
        "urdf_joint_limit_violations": violations,
        "end_position_unit": "metre", "end_coordinate_frame": "bodyj4_Link",
        "end_orientation": "fixed-axis XYZ RPY in radians; rotation matrix Rz(yaw) @ Ry(pitch) @ Rx(roll)",
        "end_link": "left_end_effector_link/right_end_effector_link (flange/gripper mount, not fingertip)",
        "fk_validation_method": "Direct URDF FK in bodyj4_Link coordinates, with unmodified observed joints. No fitting, joint offsets, sign adjustments or smoothing.",
        "fk_vs_recorded_end": errors,
        "T_urdf_world_from_torso_zero_body_joints": frames[0]["bodyj4_Link"].tolist(),
        "action_next_observation_max_abs_error": action_shift_error,
        "action_last_equals_last_observation": bool(np.array_equal(arrays["actions"][-1], obs_combined[-1])),
        "replay_source": "observation.state.joint + observation.gripper_position; actions are next-frame targets and would advance motion one frame",
        "gripper": {"order": ["left", "right"], "observed_ranges": arrays["observation.gripper_position"].min(axis=0).tolist() + arrays["observation.gripper_position"].max(axis=0).tolist(),
                    "left_range": [float(arrays["observation.gripper_position"][:,0].min()), float(arrays["observation.gripper_position"][:,0].max())],
                    "right_range": [float(arrays["observation.gripper_position"][:,1].min()), float(arrays["observation.gripper_position"][:,1].max())],
                    "changed_frames": gripper_change.tolist(),
                    "units_status": "Values lie in [0,1], consistent with normalized aperture, not metres. Metadata does not provide physical aperture calibration.",
                    "urdf_drive_joint": "Left_1_Joint", "urdf_drive_range_rad": [-0.91, 0.0],
                    "urdf_demo_open_rad": 0.0,
                    "physical_width_mapping": "Not measured; any conversion of normalized aperture to URDF drive angle or fingertip spacing is an explicit modelling assumption."},
        "remaining_unknowns": ["Camera extrinsics and intrinsics must be established separately from the provided camera files/video; FK itself does not determine them.",
                               "Base, body and neck joint states are absent. Arm motion and recorded end are fully defined in bodyj4_Link; whole-body world placement is a scene modelling choice.",
                               "Gripper physical aperture calibration is absent.",
                               "Object poses, object trajectories and contact forces are not recorded in this parquet file."]
    }
    trajectory = {"schema_version": 1, "fps": float(info["fps"]), "frame_count": len(joints),
                  "joint_names": names, "joint_mapping": mapping,
                  "coordinate_frame": "bodyj4_Link", "length_unit": "metre", "angle_unit": "radian",
                  "matrix_convention": "row-major nested 4x4; column vectors; link_poses_torso[link] maps link coordinates to bodyj4_Link",
                  "end_orientation_convention": audit["end_orientation"],
                  "gripper_order": ["left", "right"], "gripper_units": "normalized aperture, physical mapping uncalibrated",
                  "T_urdf_world_from_torso_zero_body_joints": frames[0]["bodyj4_Link"].tolist(),
                  "frames": output_frames}
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "trajectory.json").write_text(json.dumps(trajectory, ensure_ascii=False, separators=(",", ":")) + "\n")
    (DATA / "trajectory_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"outputs": [str(DATA / "trajectory.json"), str(DATA / "trajectory_audit.json")],
                      "frame_count": len(joints), "fk_errors": errors, "actions_next_observation_error": action_shift_error,
                      "gripper_change_frames": gripper_change.tolist()}, indent=2))


if __name__ == "__main__":
    main()
