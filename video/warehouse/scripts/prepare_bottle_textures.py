"""Extract product-label pixels only; no scene imagery is used on the bottle body."""
from pathlib import Path
import json
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "sim_rgb_blender/assets"
OUT.mkdir(parents=True, exist_ok=True)
SOURCE = ROOT / "原始视频/右腕部episode_000000.mp4"
capture = cv2.VideoCapture(str(SOURCE))


def extract(frame, corners, filename, size=(384, 1024)):
    capture.set(cv2.CAP_PROP_POS_FRAMES, frame)
    ok, img = capture.read()
    if not ok:
        raise RuntimeError(f"Cannot read frame {frame}")
    w, h = size
    dst = np.array([[0, 0], [w-1, 0], [w-1, h-1], [0, h-1]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(np.array(corners, np.float32), dst)
    rectified = cv2.warpPerspective(img, H, size, flags=cv2.INTER_CUBIC)
    # A label mask limits imagery to the physical adhesive panel.
    alpha = np.full((h, w), 255, np.uint8)
    radius = int(w*.20)
    for row in range(radius):
        pad = int(radius - np.sqrt(max(0, radius**2-(radius-row)**2)))
        alpha[row, :pad] = 0
        alpha[row, w-pad:] = 0
    rgba = cv2.cvtColor(rectified, cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = alpha
    cv2.imwrite(str(OUT / filename), rgba)
    return {"source_video": str(SOURCE.relative_to(ROOT)), "source_frame_index": frame,
            "source_quad_px": corners, "output": filename, "output_size": list(size),
            "homography_source_to_texture": H.tolist()}


# Bottle is inverted in this close view: image top points toward its base.
back = extract(85, [[302,262], [383,268], [394,479], [291,479]], "bottle_label.png")
back["coverage_note"] = "Back panel barcode, fine print, iridescence and QR region are source pixels. The final neck-side end of the panel is outside the source image; this visible crop is fitted to the model label. No hidden wording is fabricated."
# A complete pink brand panel on another bottle in the same source episode.
front = extract(42, [[100,171], [162,191], [122,237], [60,202]], "bottle_label_front.png", (512, 768))
front_image = cv2.imread(str(OUT / "bottle_label_front.png"), cv2.IMREAD_UNCHANGED)
front_image = cv2.rotate(front_image, cv2.ROTATE_90_COUNTERCLOCKWISE)
front_image = cv2.resize(front_image, (512, 768), interpolation=cv2.INTER_CUBIC)
cv2.imwrite(str(OUT / "bottle_label_front.png"), front_image)
front["post_rotation_degrees"] = 90
front["post_rotation_direction"] = "counterclockwise; orient brand toward cap"
front["coverage_note"] = "Pink LUX front brand panel from an unobstructed bottle; projective correction only."
(OUT / "bottle_texture_sources.json").write_text(json.dumps({"back":back,"front":front}, ensure_ascii=False, indent=2)+"\n")
print("Extracted", OUT / "bottle_label.png", OUT / "bottle_label_front.png")
