"""Photorealistic 3D perspective-warped Iron Man Mark 85 helmet & interlocking suit-up renderer."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np

from .config import ROOT_DIR

_HELMET_ASSET = ROOT_DIR / "assets" / "ironman_helmet.png"

# Cached RGBA helmet texture & pre-split 3-piece interlocking armor plates
_CACHED_RGBA: Optional[np.ndarray] = None
_CACHED_PARTS: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = None


def _load_helmet_assets() -> Optional[Tuple[np.ndarray, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]]:
    global _CACHED_RGBA, _CACHED_PARTS
    if _CACHED_RGBA is not None and _CACHED_PARTS is not None:
        return _CACHED_RGBA, _CACHED_PARTS
    if not _HELMET_ASSET.exists():
        return None

    rgba = cv2.imread(str(_HELMET_ASSET), cv2.IMREAD_UNCHANGED)
    if rgba is None or rgba.shape[2] != 4:
        return None

    h, w = rgba.shape[:2]

    # Split photorealistic helmet into 4 interlocking mechanical zones for cinematic suit-up:
    # 1. Left cheek/temple shell   2. Right cheek/temple shell
    # 3. Lower jaw/chin guard      4. Central gold-titanium faceplate + crown
    yy, xx = np.mgrid[0:h, 0:w]
    nx = xx / float(w)
    ny = yy / float(h)

    left_mask = (nx < 0.24) & (ny >= 0.22) & (ny <= 0.82)
    right_mask = (nx > 0.76) & (ny >= 0.22) & (ny <= 0.82)
    jaw_mask = (ny > 0.76) & (~left_mask) & (~right_mask)
    faceplate_mask = (~left_mask) & (~right_mask) & (~jaw_mask)

    def _mask_rgba(mask: np.ndarray) -> np.ndarray:
        out = rgba.copy()
        out[:, :, 3] = np.where(mask, rgba[:, :, 3], 0)
        return out

    _CACHED_RGBA = rgba
    _CACHED_PARTS = (
        _mask_rgba(left_mask),
        _mask_rgba(right_mask),
        _mask_rgba(jaw_mask),
        _mask_rgba(faceplate_mask),
    )
    return _CACHED_RGBA, _CACHED_PARTS


def _alpha_blend(dst_bgr: np.ndarray, src_rgba: np.ndarray, opacity: float = 1.0) -> None:
    alpha = (src_rgba[:, :, 3].astype(np.float32) / 255.0) * opacity
    if float(alpha.max()) < 0.01:
        return
    a3 = alpha[:, :, None]
    dst_bgr[:] = np.clip(
        src_rgba[:, :, :3].astype(np.float32) * a3 + dst_bgr.astype(np.float32) * (1.0 - a3),
        0,
        255,
    ).astype(np.uint8)


def _compute_face_quad(face_landmarks, w: int, h: int) -> np.ndarray:
    """Compute 4-point 3D perspective destination quad [top, right, bottom, left] on user's head."""
    lm = face_landmarks.landmark
    forehead = np.array([lm[10].x * w, lm[10].y * h], dtype=np.float32)
    chin = np.array([lm[152].x * w, lm[152].y * h], dtype=np.float32)
    left_cheek = np.array([lm[234].x * w, lm[234].y * h], dtype=np.float32)
    right_cheek = np.array([lm[454].x * w, lm[454].y * h], dtype=np.float32)

    # Expand quad slightly around the face to give realistic armored helmet thickness
    center = 0.25 * (forehead + chin + left_cheek + right_cheek)
    up_vec = forehead - chin
    side_vec = right_cheek - left_cheek

    top_pt = forehead + up_vec * 0.22
    bot_pt = chin - up_vec * 0.09
    left_pt = left_cheek - side_vec * 0.14
    right_pt = right_cheek + side_vec * 0.14

    # Slight recentering so eyes sit right on the helmet's eye slits (y ≈ 0.485)
    eye_mid = np.array(
        [0.5 * (lm[33].x + lm[263].x) * w, 0.5 * (lm[33].y + lm[263].y) * h],
        dtype=np.float32,
    )
    quad_mid = 0.5 * (top_pt + bot_pt)
    shift = (eye_mid - quad_mid) * 0.35
    return np.array([top_pt + shift, right_pt + shift, bot_pt + shift, left_pt + shift], dtype=np.float32)


def _warp_and_blend(
    frame: np.ndarray,
    part_rgba: np.ndarray,
    src_quad: np.ndarray,
    dst_quad: np.ndarray,
    offset_xy: Tuple[float, float] = (0.0, 0.0),
    opacity: float = 1.0,
) -> None:
    if opacity <= 0.01:
        return
    h, w = frame.shape[:2]
    shifted_dst = dst_quad + np.array([offset_xy[0], offset_xy[1]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(src_quad, shifted_dst)
    warped = cv2.warpPerspective(
        part_rgba,
        M,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    _alpha_blend(frame, warped, opacity=opacity)


def draw_ironman_face_mask(frame: np.ndarray, face_landmarks, progress: float = 1.0) -> None:
    """Warp the photorealistic 3D Mark 85 helmet onto the tracked face with interlocking suit-up."""
    loaded = _load_helmet_assets()
    if loaded is None:
        return
    full_rgba, (left_shell, right_shell, jaw_guard, faceplate) = loaded
    th, tw = full_rgba.shape[:2]

    # Source reference quad on the 362x512 helmet texture: [top, right, bottom, left]
    src_quad = np.array(
        [
            [tw * 0.50, th * 0.02],
            [tw * 0.98, th * 0.50],
            [tw * 0.50, th * 0.98],
            [tw * 0.02, th * 0.50],
        ],
        dtype=np.float32,
    )
    dst_quad = _compute_face_quad(face_landmarks, frame.shape[1], frame.shape[0])
    head_w = float(np.linalg.norm(dst_quad[1] - dst_quad[3]))
    head_h = float(np.linalg.norm(dst_quad[2] - dst_quad[0]))

    p = max(0.0, min(1.0, progress))

    if p >= 0.99:
        # Fully locked in: single ultra-fast perspective warp of complete photorealistic helmet
        _warp_and_blend(frame, full_rgba, src_quad, dst_quad, opacity=1.0)
        return

    # Cinematic 4-piece interlocking armor assembly (0.0 -> 0.99):
    def ease_out(v: float) -> float:
        c = max(0.0, min(1.0, v))
        return 1.0 - (1.0 - c) ** 3

    # 1. Left & Right side shells snap inward (0.0 -> 0.45)
    side_p = ease_out(p / 0.45)
    side_shift = (1.0 - side_p) * head_w * 0.75
    _warp_and_blend(frame, left_shell, src_quad, dst_quad, offset_xy=(-side_shift, 0.0), opacity=min(1.0, side_p * 1.4))
    _warp_and_blend(frame, right_shell, src_quad, dst_quad, offset_xy=(side_shift, 0.0), opacity=min(1.0, side_p * 1.4))

    # 2. Jaw/Chin guard slides up and locks (0.18 -> 0.62)
    if p > 0.18:
        jaw_p = ease_out((p - 0.18) / 0.44)
        jaw_shift = (1.0 - jaw_p) * head_h * 0.65
        _warp_and_blend(frame, jaw_guard, src_quad, dst_quad, offset_xy=(0.0, jaw_shift), opacity=min(1.0, jaw_p * 1.5))

    # 3. Iconic Gold-Titanium Faceplate slams down from above (0.32 -> 0.85)
    if p > 0.32:
        fp_p = ease_out((p - 0.32) / 0.53)
        fp_shift = -(1.0 - fp_p) * head_h * 0.95
        _warp_and_blend(frame, faceplate, src_quad, dst_quad, offset_xy=(0.0, fp_shift), opacity=min(1.0, fp_p * 1.6))

    # 4. Cyan arc-reactor seam flash right as faceplate locks (0.82 -> 0.99)
    if p > 0.82:
        flash = math.sin(((p - 0.82) / 0.17) * math.pi)
        center_pt = tuple(np.mean(dst_quad, axis=0).astype(int))
        glow = np.zeros_like(frame)
        cv2.circle(glow, center_pt, int(head_w * 0.55), (255, 225, 90), -1)
        glow = cv2.GaussianBlur(glow, (51, 51), 0)
        cv2.addWeighted(frame, 1.0, glow, 0.45 * flash, 0, frame)
