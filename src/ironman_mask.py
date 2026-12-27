"""Real-time 3D FaceMesh-anchored Iron Man Mark 85 helmet & faceplate renderer."""

from __future__ import annotations

import cv2
import numpy as np

# MediaPipe FaceMesh landmark polygons for realistic Mark 85 armor plates
_HELMET_OUTER = [
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
]
_GOLD_FACEPLATE = [
    151, 337, 299, 333, 298, 301, 368, 264, 447, 366, 401, 435,
    367, 364, 394, 395, 369, 396, 175, 171, 140, 170, 169, 135,
    215, 177, 137, 227, 34, 139, 71, 68, 104, 69, 108,
]
_CHIN_PLATE = [172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 435, 367, 175, 135, 215]
_LEFT_EYE = [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7]
_RIGHT_EYE = [362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382]
_BROW_LEFT = [70, 63, 105, 66, 107, 9]
_BROW_RIGHT = [9, 336, 296, 334, 293, 300]
_MOUTH_SLIT = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291]


def _pts(face_landmarks, indices, w: int, h: int, y_offset_px: float = 0.0) -> np.ndarray:
    arr = [
        [int(face_landmarks.landmark[i].x * w), int(face_landmarks.landmark[i].y * h + y_offset_px)]
        for i in indices
    ]
    return np.array(arr, dtype=np.int32)


def draw_ironman_face_mask(frame: np.ndarray, face_landmarks, progress: float = 1.0) -> None:
    """Overlay a metallic crimson-and-gold Mark 85 helmet onto the tracked face.

    progress: 0.0 -> 1.0 animates the gold faceplate slamming down into place!
    """
    h, w = frame.shape[:2]
    p = max(0.0, min(1.0, progress))
    # Smooth ease-out cubic for faceplate drop
    eased = 1.0 - (1.0 - p) ** 3

    overlay = frame.copy()

    # 1. Outer Crimson Titanium Helmet Shell (slight scale expansion around face centroid)
    outer = _pts(face_landmarks, _HELMET_OUTER, w, h)
    cx, cy = np.mean(outer, axis=0)
    expanded_outer = np.round((outer - [cx, cy]) * np.array([1.14, 1.18]) + [cx, cy]).astype(np.int32)
    cv2.fillPoly(overlay, [expanded_outer], (22, 22, 165))  # Deep metallic crimson (BGR)
    cv2.polylines(overlay, [expanded_outer], True, (35, 35, 220), 2, cv2.LINE_AA)

    # 2. Sliding Gold-Titanium Faceplate (animates down from forehead during suit-up)
    face_h = float(np.max(outer[:, 1]) - np.min(outer[:, 1]))
    drop_offset = -(1.0 - eased) * face_h * 0.85

    gold_poly = _pts(face_landmarks, _GOLD_FACEPLATE, w, h, y_offset_px=drop_offset)
    cv2.fillPoly(overlay, [gold_poly], (42, 180, 232))  # Rich metallic gold (BGR)
    cv2.polylines(overlay, [gold_poly], True, (25, 110, 165), 2, cv2.LINE_AA)

    # Subtle metallic highlight sheen across the upper faceplate
    sheen = frame.copy()
    cv2.fillPoly(sheen, [gold_poly], (130, 235, 255))
    cv2.addWeighted(sheen, 0.14 * eased, overlay, 1.0 - 0.14 * eased, 0, overlay)

    # 3. Crimson Chin Guard & Armor Seam Lines
    chin_poly = _pts(face_landmarks, _CHIN_PLATE, w, h, y_offset_px=drop_offset * 0.5)
    cv2.fillPoly(overlay, [chin_poly], (24, 28, 175))
    cv2.polylines(overlay, [chin_poly], True, (18, 18, 95), 2, cv2.LINE_AA)

    # Mechanical armor brow & jaw contour lines
    brow_l = _pts(face_landmarks, _BROW_LEFT, w, h, y_offset_px=drop_offset)
    brow_r = _pts(face_landmarks, _BROW_RIGHT, w, h, y_offset_px=drop_offset)
    mouth_slit = _pts(face_landmarks, _MOUTH_SLIT, w, h, y_offset_px=drop_offset)
    cv2.polylines(overlay, [brow_l], False, (18, 25, 70), 2, cv2.LINE_AA)
    cv2.polylines(overlay, [brow_r], False, (18, 25, 70), 2, cv2.LINE_AA)
    cv2.polylines(overlay, [mouth_slit], False, (20, 30, 80), 2, cv2.LINE_AA)

    # Blend armor onto frame cleanly
    cv2.addWeighted(overlay, 0.88, frame, 0.12, 0, frame)

    # 4. Glowing Cyan Arc-Powered Eye Slits (power on once faceplate locks > 60%)
    if eased > 0.55:
        glow_alpha = min(1.0, (eased - 0.55) / 0.45)
        eye_l = _pts(face_landmarks, _LEFT_EYE, w, h, y_offset_px=drop_offset)
        eye_r = _pts(face_landmarks, _RIGHT_EYE, w, h, y_offset_px=drop_offset)

        # Outer cyan bloom
        bloom = np.zeros_like(frame)
        cv2.fillPoly(bloom, [eye_l, eye_r], (255, 230, 90))
        bloom = cv2.GaussianBlur(bloom, (21, 21), 0)
        cv2.addWeighted(frame, 1.0, bloom, 0.95 * glow_alpha, 0, frame)

        # Bright white-cyan core inside eye slits
        core = frame.copy()
        cv2.fillPoly(core, [eye_l, eye_r], (255, 252, 220))
        cv2.polylines(core, [eye_l, eye_r], True, (255, 220, 60), 1, cv2.LINE_AA)
        cv2.addWeighted(core, 0.92 * glow_alpha, frame, 1.0 - 0.92 * glow_alpha, 0, frame)
