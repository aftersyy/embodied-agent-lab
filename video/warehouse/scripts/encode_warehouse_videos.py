"""Encode and verify the warehouse variant after all 345 renders complete.

Run from any directory with the existing sim_rgb_blender/.venv Python runtime.
The original and warm-light deliveries are read-only inputs.
"""

from pathlib import Path
import argparse
import csv
import json
import subprocess

import cv2
import numpy as np

from encode_videos import FFMPEG, SOURCES, decode_check, digest, montage_row, raw_encoder
from encode_warm_videos import index_render_records, read_frame, read_json, require


ORIGINAL = Path(__file__).resolve().parents[1]
ROOT = ORIGINAL.parent
WARM = ORIGINAL / "warm_light"
WAREHOUSE = ORIGINAL / "warehouse"
CAMERAS = tuple(SOURCES)
MATRIX_TOLERANCE = 1e-5
TIME_TOLERANCE = 1e-5


def check_previous_deliveries():
    """Compare existing outputs with their saved, completed verification reports."""
    neutral_report = read_json(ORIGINAL / "data" / "verification.json")
    warm_report = read_json(WARM / "data" / "verification.json")
    expected = {}
    expected[ORIGINAL / "scene_replay.blend"] = neutral_report["blend_sha256"]
    expected[WARM / "scene_replay_warm.blend"] = warm_report["warm_blend_sha256"]
    for base, report, suffix, comparison in (
        (ORIGINAL, neutral_report, "", "comparison_source_vs_sim.mp4"),
        (WARM, warm_report, "_warm", "comparison_neutral_vs_warm.mp4"),
    ):
        for key in CAMERAS:
            expected[base / "videos" / f"sim_rgb_{key}{suffix}.mp4"] = report["videos"][key]["sha256"]
        expected[base / "videos" / f"sim_rgb_three_views{suffix}.mp4"] = report["preview"]["sha256"]
        expected[base / "videos" / comparison] = report["comparison"]["sha256"]
    expected[ORIGINAL / "data" / "trajectory.json"] = warm_report["trajectory_sha256"]
    expected[ORIGINAL / "data" / "scene_config.json"] = warm_report["scene_config_sha256"]
    expected[ORIGINAL / "render_progress.json"] = warm_report["original_render_log_sha256"]
    expected[WARM / "render_progress.json"] = warm_report["warm_render_log_sha256"]
    expected[WARM / "data" / "lighting_variant.json"] = warm_report["lighting_variant"]["sha256"]
    expected[ROOT / "原始视频" / "episode_000000.parquet"] = warm_report["parquet_sha256"]
    for key, filename in SOURCES.items():
        expected[ROOT / "原始视频" / filename] = warm_report["source_files"][key]["sha256"]
    checked = []
    for path, previous_hash in expected.items():
        actual_hash = digest(path)
        require(actual_hash == previous_hash, f"Previously verified file changed: {path}")
        checked.append({"file": str(path.relative_to(ROOT)), "sha256": actual_hash})
    return {"status": "PASS", "checked_file_count": len(checked), "files": checked}


def validate_inputs(trajectory, config):
    count, fps = trajectory["frame_count"], trajectory["fps"]
    require(count == 115 and abs(fps - 30.0) < 1e-9,
            f"Expected the original 115-frame, 30-fps episode; got {count}, {fps}")
    require([frame["frame_index"] for frame in trajectory["frames"]] == list(range(count)),
            "Trajectory frames are missing, duplicated or out of order")
    nominal_error = max(abs(frame["timestamp"] - frame["frame_index"] / fps)
                        for frame in trajectory["frames"])
    require(nominal_error < TIME_TOLERANCE, "Trajectory timestamps do not match 30 fps")
    for base in (WARM, WAREHOUSE):
        for key in CAMERAS:
            paths = sorted((base / "frames" / key).glob("*.png"))
            require([path.name for path in paths] == [f"{i:06d}.png" for i in range(count)],
                    f"Incomplete PNG sequence: {base / 'frames' / key}")
    variant_path = WAREHOUSE / "data" / "environment_variant.json"
    variant = read_json(variant_path)
    require(variant["task_state_preserved"] is True, "Environment edit did not preserve task state")
    require(variant["preserved_task_state_before"] == variant["preserved_task_state_after"],
            "Task-state fingerprints differ before and after the environment edit")
    require(Path(variant["source_blend"]).name == "scene_replay_warm.blend",
            "The warehouse environment must be based on the saved warm-light scene")
    require(variant["source_blend_sha256"] == digest(WARM / "scene_replay_warm.blend"),
            "Warehouse source hash does not match the preserved warm scene")
    require(variant["warehouse_blend_sha256"] == digest(WAREHOUSE / "scene_replay_warehouse.blend"),
            "Warehouse Blender file differs from its environment-edit record")
    previous_checks = check_previous_deliveries()
    warm_log, warm = index_render_records(WARM / "render_progress.json", count, fps)
    warehouse_log, warehouse = index_render_records(WAREHOUSE / "render_progress.json", count, fps)
    errors = {key: {"warehouse_vs_trajectory": 0.0, "warm_vs_trajectory": 0.0,
                    "warehouse_vs_warm": 0.0} for key in CAMERAS}
    for frame in trajectory["frames"]:
        for key in CAMERAS:
            camera = config["cameras"][key]
            predicted = np.asarray(camera["T_parent_from_camera_blender"], dtype=float)
            if camera.get("parent_link"):
                predicted = np.asarray(frame["link_poses_torso"][camera["parent_link"]]) @ predicted
            pair = (key, frame["frame_index"])
            for name, left, right in (
                ("warehouse_vs_trajectory", warehouse[pair], predicted),
                ("warm_vs_trajectory", warm[pair], predicted),
                ("warehouse_vs_warm", warehouse[pair], warm[pair]),
            ):
                error = float(np.max(np.abs(left - right)))
                errors[key][name] = max(errors[key][name], error)
                require(error < MATRIX_TOLERANCE, f"Camera pose mismatch {name}, {pair}: {error}")
    return {
        "previous_deliveries_sha256_check": previous_checks,
        "camera_pose_check": {
            "status": "PASS", "warehouse_renders_checked": len(warehouse),
            "warm_renders_checked": len(warm),
            "maximum_matrix_element_error_by_camera": errors,
            "matrix_element_tolerance": MATRIX_TOLERANCE,
            "reference": "Original scene_config camera mounts and trajectory link_poses_torso",
        },
        "trajectory_nominal_timestamp_max_error_s": nominal_error,
        "environment_variant": {
            "file": "data/environment_variant.json", "sha256": digest(variant_path),
            "task_state_preserved": True, "before_after_fingerprints_equal": True,
            "source_blend_sha256": variant["source_blend_sha256"],
            "warehouse_blend_sha256": variant["warehouse_blend_sha256"],
        },
        "render": {key: value for key, value in warehouse_log.items() if key != "records"},
        "warm_reference_render": {key: value for key, value in warm_log.items() if key != "records"},
    }


def write_alignment(trajectory):
    with (WAREHOUSE / "data" / "frame_alignment.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "source_frame_index", "parquet_frame_index", "blender_frame",
            "timestamp_parquet_s", "timestamp_video_s",
            "neutral_head_frame", "neutral_left_wrist_frame", "neutral_right_wrist_frame",
            "warm_head_frame", "warm_left_wrist_frame", "warm_right_wrist_frame",
            "warehouse_head_frame", "warehouse_left_wrist_frame", "warehouse_right_wrist_frame",
        ])
        for frame in trajectory["frames"]:
            i = frame["frame_index"]
            writer.writerow([i, i, i + 1, frame["timestamp"], i / trajectory["fps"], *([i] * 9)])


def encode_montages(trajectory, config, videos):
    count, fps = trajectory["frame_count"], trajectory["fps"]
    preview_path = videos / "sim_rgb_three_views_warehouse.mp4"
    comparison_path = videos / "comparison_warm_room_vs_warehouse.mp4"
    preview = raw_encoder(preview_path, 1504, 424, fps, count)
    comparison = raw_encoder(comparison_path, 1504, 848, fps, count)
    differences = {key: [] for key in CAMERAS}
    try:
        for i in range(count):
            warm_frames, warehouse_frames = {}, {}
            for key in CAMERAS:
                dimensions = config["cameras"][key]["resolution"]
                warm = read_frame(WARM, key, i, dimensions)
                warehouse = read_frame(WAREHOUSE, key, i, dimensions)
                warm_frames[key], warehouse_frames[key] = warm, warehouse
                differences[key].append(float(np.abs(
                    warehouse.astype(np.int16) - warm.astype(np.int16)).mean()))
            warm_row = montage_row(warm_frames, i, "WARM ROOM")
            warehouse_row = montage_row(warehouse_frames, i, "WAREHOUSE")
            combined = np.vstack([warm_row, warehouse_row])
            preview.stdin.write(warehouse_row.tobytes())
            comparison.stdin.write(combined.tobytes())
            if i in (0, 46, 85):
                path = WAREHOUSE / f"comparison_warm_room_vs_warehouse_{i:03d}.jpg"
                require(cv2.imwrite(str(path), combined), f"Could not write {path}")
        preview.stdin.close()
        comparison.stdin.close()
        preview_code, comparison_code = preview.wait(), comparison.wait()
        require(preview_code == 0 and comparison_code == 0,
                f"Montage encoders failed: {preview_code}, {comparison_code}")
    except BaseException:
        for process in (preview, comparison):
            if process.poll() is None:
                process.terminate()
            process.wait()
        raise
    summary = {}
    for key, values in differences.items():
        require(min(values) > 0, f"Warehouse frames are identical to the warm room for {key}")
        summary[key] = {"mean_absolute_rgb_difference_8bit": float(np.mean(values)),
                        "minimum_per_frame_mean_absolute_rgb_difference_8bit": min(values)}
    return {
        "preview": decode_check(preview_path, count, [1504, 424], fps),
        "comparison": decode_check(comparison_path, count, [1504, 848], fps),
        "rendered_appearance_difference_vs_warm_room": summary,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-inputs", action="store_true",
                        help="Check complete frames, hashes and camera poses without encoding or writing files")
    args = parser.parse_args()
    trajectory = read_json(ORIGINAL / "data" / "trajectory.json")
    config = read_json(ORIGINAL / "data" / "scene_config.json")
    report = validate_inputs(trajectory, config)
    if args.validate_inputs:
        print(json.dumps(report["camera_pose_check"], indent=2), flush=True)
        print("WAREHOUSE_RENDER_INPUTS_VERIFIED", flush=True)
        return
    count, fps = trajectory["frame_count"], trajectory["fps"]
    videos = WAREHOUSE / "videos"
    videos.mkdir(parents=True, exist_ok=True)
    report.update({
        "status": "FRAME_ENCODING_CAMERA_AND_PRESERVATION_CHECKS_PASS",
        "frame_count": count, "fps": fps,
        "time_alignment": "source i = parquet i = Blender i+1 = neutral sim i = warm sim i = warehouse sim i",
        "videos": {}, "warm_reference_videos": {}, "source_files": {},
        "limitations": config["assumptions"],
    })
    for key, filename in SOURCES.items():
        target = videos / f"sim_rgb_{key}_warehouse.mp4"
        subprocess.run([
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(fps),
            "-start_number", "0", "-i", str(WAREHOUSE / "frames" / key / "%06d.png"),
            "-frames:v", str(count), "-c:v", "libx264", "-preset", "medium", "-crf", "17",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(target),
        ], check=True)
        dimensions = config["cameras"][key]["resolution"]
        report["videos"][key] = decode_check(target, count, dimensions, fps)
        report["warm_reference_videos"][key] = decode_check(
            WARM / "videos" / f"sim_rgb_{key}_warm.mp4", count, dimensions, fps)
        report["source_files"][key] = decode_check(ROOT / "原始视频" / filename, count, dimensions, fps)
        print("WAREHOUSE_VERIFIED", key, count, dimensions, flush=True)
    report.update(encode_montages(trajectory, config, videos))
    write_alignment(trajectory)
    # Re-check the earlier deliveries after all writes, not only before encoding.
    report["previous_deliveries_sha256_check"] = check_previous_deliveries()
    report["parquet_sha256"] = digest(ROOT / "原始视频" / "episode_000000.parquet")
    report["original_blend_sha256"] = digest(ORIGINAL / "scene_replay.blend")
    report["warm_blend_sha256"] = digest(WARM / "scene_replay_warm.blend")
    report["warehouse_blend_sha256"] = digest(WAREHOUSE / "scene_replay_warehouse.blend")
    report["trajectory_sha256"] = digest(ORIGINAL / "data" / "trajectory.json")
    report["scene_config_sha256"] = digest(ORIGINAL / "data" / "scene_config.json")
    report["warehouse_render_log_sha256"] = digest(WAREHOUSE / "render_progress.json")
    report["warm_render_log_sha256"] = digest(WARM / "render_progress.json")
    report_path = WAREHOUSE / "data" / "verification.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("ALL_WAREHOUSE_VIDEOS_VERIFIED", flush=True)


if __name__ == "__main__":
    main()
