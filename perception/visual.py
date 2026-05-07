"""
Visual perception module.

Loads a single frame from an EPIC-Kitchens video (or falls back to a dummy
frame) and returns a scene description: which risk objects and need objects
are detected.

Detection is intentionally rule-based (HSV color thresholds) so it runs
without any ML model. Swap detect_objects() for a real detector later.
"""

import os
import cv2
import numpy as np

# Objects that imply danger if the human is near them.
RISK_OBJECT_LABELS = {"flame", "fire", "knife", "hot_surface"}

# Objects the human might need handed to them.
NEED_OBJECT_LABELS = {"spatula", "cup", "bowl", "utensil"}


def load_frame_from_video(video_path: str, frame_index: int = 30) -> np.ndarray:
    """Return a single BGR frame from an MP4.  Falls back to dummy if path missing."""
    if not os.path.exists(video_path):
        return _dummy_frame()
    cap = cv2.VideoCapture(video_path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        return _dummy_frame()
    return frame


def _dummy_frame() -> np.ndarray:
    """512x512 BGR frame: orange blob (flame proxy) in top-left, tan blob (utensil proxy) center."""
    frame = np.zeros((512, 512, 3), dtype=np.uint8)
    # orange region — flame proxy (high R, mid G, low B in BGR: B=0, G=100, R=220)
    frame[50:150, 50:150] = (0, 100, 220)
    # tan region — utensil proxy (B=80, G=130, R=180)
    frame[220:300, 220:320] = (80, 130, 180)
    return frame


def detect_objects(frame: np.ndarray) -> dict:
    """
    Detect risk and need objects using HSV color heuristics.

    Returns:
        {
          "all_detected": [str, ...],
          "risk_objects": [str, ...],   # subset of RISK_OBJECT_LABELS
          "need_objects": [str, ...],   # subset of NEED_OBJECT_LABELS
          "human_pose": str,            # stub — always "standing"
        }
    """
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    detected = []

    # Flame/fire: orange-red hue (0-15 or 160-180), high saturation, high value
    flame_mask = _hsv_mask(hsv, [(0, 15), (160, 180)], s_min=120, v_min=120)
    if _has_enough_pixels(flame_mask, min_frac=0.002):
        detected.append("flame")

    # Hot surface / glowing coil: similar orange, broader range
    hot_mask = _hsv_mask(hsv, [(10, 25)], s_min=100, v_min=100)
    if _has_enough_pixels(hot_mask, min_frac=0.003) and "flame" not in detected:
        detected.append("hot_surface")

    # Knife/utensil: silver/grey — low saturation, mid-high value
    silver_mask = _saturation_mask(hsv, s_max=40, v_min=100, v_max=210)
    if _has_enough_pixels(silver_mask, min_frac=0.003):
        detected.append("knife")
        detected.append("utensil")

    # Cup/bowl: brown/tan hue (15-30), mid saturation
    tan_mask = _hsv_mask(hsv, [(15, 30)], s_min=40, v_min=80)
    if _has_enough_pixels(tan_mask, min_frac=0.003):
        detected.append("cup")
        detected.append("bowl")

    risk_found = [o for o in detected if o in RISK_OBJECT_LABELS]
    need_found = [o for o in detected if o in NEED_OBJECT_LABELS]

    return {
        "all_detected": detected,
        "risk_objects": risk_found,
        "need_objects": need_found,
        "human_pose": "standing",  # stub — replace with real pose estimator
    }


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _hsv_mask(
    hsv: np.ndarray,
    hue_ranges: list,
    s_min: int = 0,
    v_min: int = 0,
) -> np.ndarray:
    mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
    for h_lo, h_hi in hue_ranges:
        lo = np.array([h_lo, s_min, v_min])
        hi = np.array([h_hi, 255, 255])
        mask = cv2.bitwise_or(mask, cv2.inRange(hsv, lo, hi))
    return mask


def _saturation_mask(
    hsv: np.ndarray,
    s_max: int,
    v_min: int,
    v_max: int,
) -> np.ndarray:
    lo = np.array([0, 0, v_min])
    hi = np.array([180, s_max, v_max])
    return cv2.inRange(hsv, lo, hi)


def _has_enough_pixels(mask: np.ndarray, min_frac: float = 0.005) -> bool:
    return cv2.countNonZero(mask) / mask.size >= min_frac
