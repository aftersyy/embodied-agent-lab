"""Encode and verify the warm-light render without changing the original run.

Run after all 345 warm PNG frames and the complete render log are present:
    sim_rgb_blender/.venv/bin/python sim_rgb_blender/scripts/encode_warm_videos.py
"""

from pathlib import Path
import argparse
import csv
import json
import subprocess

import cv2
import numpy as np

# Share the already used encoding, montage and full-stream decoding checks.
# Importing this module does not run its main() or write original outputs.
from encode_videos import FFMPEG, SOURCES, decode_check, digest, montage_row, raw_encoder


ORIGINAL = Path(__file__).resolve().parents[1]
ROOT = ORIGINAL.parent
WARM = ORIGINAL / "warm_light"
CAMERAS = tuple(SOURCES)
MATRIX_TOLERANCE = 1e-5
TIME_TOLERANCE = 1e-5


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def index_render_records(path, count, fps):
    log = read_json(path)
    records = log["records"]
    expected = {(key, i) for key in CAMERAS for i in range(count)}
    indexed = {}
    for record in records:
        pair = (record["camera"], record["source_frame_index"])
        require(pair in expected, f"Unexpected camera/frame in {path}: {pair}")
        require(pair not in indexed, f"Duplicate render record in {path}: {pair}")
        require(record["blender_frame"] == pair[1] + 1,
                f"Blender frame mismatch in {path}: {pair}")
        require(abs(record["timestamp"] - pair[1] / fps) < TIME_TOLERANCE,
                f"Render timestamp mismatch in {path}: {pair}")
        matrix = np.asarray(record["T_torso_from_camera_blender"], dtype=float)
        require(matrix.shape == (4, 4) and bool(np.isfinite(matrix).all()),
                f"Invalid camera matrix in {path}: {pair}")
        indexed[pair] = matrix
    missing = expected - indexed.keys()
    require(not missing, f"Incomplete render log {path}: missing {len(missing)} records")
    return log, indexed


def validate_inputs(trajectory, config):
    count, fps = trajectory["frame_count"], trajectory["fps"]
    require(count == 115 and abs(fps - 30.0) < 1e-9,
            f"Expected the original 115-frame, 30-fps episode; got {count}, {fps}")
    require([f["frame_index"] for f in trajectory["frames"]] == list(range(count)),
            "Trajectory has missing, extra or out-of-order frame indices")
    nominal_error = max(abs(f["timestamp"] - f["frame_index"] / fps)
                        for f in trajectory["frames"])
    require(nominal_error < TIME_TOLERANCE, "Trajectory timestamps do not match 30 fps")
    for key in CAMERAS:
        for base in (ORIGINAL, WARM):
            sequence = sorted((base / "frames" / key).glob("*.png"))
            require([path.name for path in sequence] == [f"{i:06d}.png" for i in range(count)],
                    f"Incomplete frame sequence: {base / 'frames' / key}")
    require((WARM / "scene_replay_warm.blend").is_file(), "Warm Blender file is missing")
    lighting_path = WARM / "data" / "lighting_variant.json"
    lighting = read_json(lighting_path)
    baseline_log, baseline = index_render_records(ORIGINAL / "render_progress.json", count, fps)
    warm_log, warm = index_render_records(WARM / "render_progress.json", count, fps)
    errors = {key: {"warm_vs_trajectory": 0.0, "neutral_vs_trajectory": 0.0,
                    "warm_vs_neutral": 0.0} for key in CAMERAS}
    for frame in trajectory["frames"]:
        for key in CAMERAS:
            camera = config["cameras"][key]
            predicted = np.asarray(camera["T_parent_from_camera_blender"], dtype=float)
            if camera.get("parent_link"):
                predicted = np.asarray(frame["link_poses_torso"][camera["parent_link"]]) @ predicted
            pair = (key, frame["frame_index"])
            for name, left, right in (
                ("warm_vs_trajectory", warm[pair], predicted),
                ("neutral_vs_trajectory", baseline[pair], predicted),
                ("warm_vs_neutral", warm[pair], baseline[pair]),
            ):
                error = float(np.max(np.abs(left - right)))
                errors[key][name] = max(errors[key][name], error)
                require(error < MATRIX_TOLERANCE,
                        f"Camera pose mismatch {name}, {pair}: {error}")
    original_report = read_json(ORIGINAL / "data" / "verification.json")
    require(digest(ORIGINAL / "scene_replay.blend") == original_report["blend_sha256"],
            "The original Blender file no longer matches its verified delivery")
    for key in CAMERAS:
        path = ORIGINAL / "videos" / f"sim_rgb_{key}.mp4"
        require(digest(path) == original_report["videos"][key]["sha256"],
                f"The original {key} video no longer matches its verified delivery")
    return {
        "camera_pose_check": {
            "status": "PASS",
            "warm_renders_checked": len(warm),
            "neutral_renders_checked": len(baseline),
            "maximum_matrix_element_error_by_camera": errors,
            "matrix_element_tolerance": MATRIX_TOLERANCE,
            "reference": "Original scene_config camera mounts and trajectory link_poses_torso",
        },
        "trajectory_nominal_timestamp_max_error_s": nominal_error,
        "lighting_variant": {
            "file": "data/lighting_variant.json",
            "sha256": digest(lighting_path),
            "settings": lighting,
        },
        "render": {key: value for key, value in warm_log.items() if key != "records"},
        "original_render": {key: value for key, value in baseline_log.items() if key != "records"},
        "original_verified_delivery_preserved": True,
    }


def read_frame(base, key, index, dimensions):
    path = base / "frames" / key / f"{index:06d}.png"
    frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
    require(frame is not None, f"Cannot decode PNG: {path}")
    require((frame.shape[1], frame.shape[0]) == tuple(dimensions),
            f"Wrong PNG dimensions in {path}: {frame.shape}")
    return frame


def write_alignment(trajectory):
    fps = trajectory["fps"]
    path = WARM / "data" / "frame_alignment.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "source_frame_index", "parquet_frame_index", "blender_frame",
            "timestamp_parquet_s", "timestamp_video_s",
            "neutral_head_frame", "neutral_left_wrist_frame", "neutral_right_wrist_frame",
            "warm_head_frame", "warm_left_wrist_frame", "warm_right_wrist_frame",
        ])
        for frame in trajectory["frames"]:
            i = frame["frame_index"]
            writer.writerow([i, i, i + 1, frame["timestamp"], i / fps, i, i, i, i, i, i])


def encode_montages(trajectory, config, videos):
    count, fps = trajectory["frame_count"], trajectory["fps"]
    preview_path = videos / "sim_rgb_three_views_warm.mp4"
    comparison_path = videos / "comparison_neutral_vs_warm.mp4"
    preview = raw_encoder(preview_path, 1504, 424, fps, count)
    comparison = raw_encoder(comparison_path, 1504, 848, fps, count)
    color = {key: {"neutral_rgb": [], "warm_rgb": [], "mean_absolute_rgb_difference": []}
             for key in CAMERAS}
    try:
        for i in range(count):
            neutral_frames, warm_frames = {}, {}
            for key in CAMERAS:
                dimensions = config["cameras"][key]["resolution"]
                neutral = read_frame(ORIGINAL, key, i, dimensions)
                warm = read_frame(WARM, key, i, dimensions)
                neutral_frames[key], warm_frames[key] = neutral, warm
                color[key]["neutral_rgb"].append(neutral.mean(axis=(0, 1))[::-1])
                color[key]["warm_rgb"].append(warm.mean(axis=(0, 1))[::-1])
                color[key]["mean_absolute_rgb_difference"].append(
                    float(np.abs(warm.astype(np.int16) - neutral.astype(np.int16)).mean()))
            warm_row = montage_row(warm_frames, i, "WARM LIGHT")
            neutral_row = montage_row(neutral_frames, i, "ORIGINAL LIGHT")
            combined = np.vstack([neutral_row, warm_row])
            preview.stdin.write(warm_row.tobytes())
            comparison.stdin.write(combined.tobytes())
            if i in (0, 46, 85):
                path = WARM / f"comparison_neutral_vs_warm_{i:03d}.jpg"
                require(cv2.imwrite(str(path), combined), f"Could not write {path}")
        preview.stdin.close()
        comparison.stdin.close()
        preview_code = preview.wait()
        comparison_code = comparison.wait()
        require(preview_code == 0 and comparison_code == 0,
                f"Montage encoders failed: {preview_code}, {comparison_code}")
    except BaseException:
        for process in (preview, comparison):
            if process.poll() is None:
                process.terminate()
            process.wait()
        raise
    summary = {}
    for key, values in color.items():
        differences = values["mean_absolute_rgb_difference"]
        require(min(differences) > 0, f"Warm frames are identical to the original for {key}")
        summary[key] = {
            "neutral_mean_rgb_8bit": np.mean(values["neutral_rgb"], axis=0).tolist(),
            "warm_mean_rgb_8bit": np.mean(values["warm_rgb"], axis=0).tolist(),
            "mean_absolute_rgb_difference_8bit": float(np.mean(differences)),
            "minimum_per_frame_mean_absolute_rgb_difference_8bit": min(differences),
        }
    return {
        "preview": decode_check(preview_path, count, [1504, 424], fps),
        "comparison": decode_check(comparison_path, count, [1504, 848], fps),
        "rendered_color_comparison": summary,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-inputs", action="store_true",
                        help="Check complete inputs and camera poses, without encoding or writing files")
    args = parser.parse_args()
    trajectory = read_json(ORIGINAL / "data" / "trajectory.json")
    config = read_json(ORIGINAL / "data" / "scene_config.json")
    report = validate_inputs(trajectory, config)
    if args.validate_inputs:
        print(json.dumps(report["camera_pose_check"], indent=2), flush=True)
        print("WARM_RENDER_INPUTS_VERIFIED", flush=True)
        return
    count, fps = trajectory["frame_count"], trajectory["fps"]
    videos = WARM / "videos"
    videos.mkdir(parents=True, exist_ok=True)
    report.update({
        "status": "FRAME_ENCODING_AND_CAMERA_POSE_CHECKS_PASS",
        "frame_count": count,
        "fps": fps,
        "time_alignment": "source i = parquet i = Blender i+1 = neutral sim i = warm sim i",
        "videos": {},
        "original_videos": {},
        "source_files": {},
        "limitations": config["assumptions"],
    })
    for key, filename in SOURCES.items():
        target = videos / f"sim_rgb_{key}_warm.mp4"
        subprocess.run([
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(fps),
            "-start_number", "0", "-i", str(WARM / "frames" / key / "%06d.png"),
            "-frames:v", str(count), "-c:v", "libx264", "-preset", "medium", "-crf", "17",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(target),
        ], check=True)
        dimensions = config["cameras"][key]["resolution"]
        report["videos"][key] = decode_check(target, count, dimensions, fps)
        report["original_videos"][key] = decode_check(
            ORIGINAL / "videos" / f"sim_rgb_{key}.mp4", count, dimensions, fps)
        report["source_files"][key] = decode_check(ROOT / "原始视频" / filename, count, dimensions, fps)
        print("WARM_VERIFIED", key, count, dimensions, flush=True)
    report.update(encode_montages(trajectory, config, videos))
    write_alignment(trajectory)
    report["parquet_sha256"] = digest(ROOT / "原始视频" / "episode_000000.parquet")
    report["original_blend_sha256"] = digest(ORIGINAL / "scene_replay.blend")
    report["warm_blend_sha256"] = digest(WARM / "scene_replay_warm.blend")
    report["trajectory_sha256"] = digest(ORIGINAL / "data" / "trajectory.json")
    report["scene_config_sha256"] = digest(ORIGINAL / "data" / "scene_config.json")
    report["warm_render_log_sha256"] = digest(WARM / "render_progress.json")
    report["original_render_log_sha256"] = digest(ORIGINAL / "render_progress.json")
    report_path = WARM / "data" / "verification.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("ALL_WARM_VIDEOS_VERIFIED", flush=True)


if __name__ == "__main__":
    main()
