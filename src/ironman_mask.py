"""Movie-style 5-stage step-by-step Nanotech + Mechanical Iron Man Mark 85 face suit-up.

Stages (over ~2.6 seconds):
  1. Jaw & Chin nanotech armor grows upward from the base of the jaw
  2. Left & Right temple/cheek crimson shells sweep up to enclose the sides
  3. Upper titanium helmet crown sweeps over the forehead & hair to seal the head
  4. Brushed gold-titanium faceplate seals across the face with glowing cyan nanotech wave
  5. Eye slits stay dark until lock-in, then ignite with bright cyan LED bloom!
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np

from .config import ROOT_DIR

_HELMET_ASSET = ROOT_DIR / "assets" / "ironman_helmet.png"

_CACHED_DARK_EYES: Optional[np.ndarray] = None
_CACHED_LIT_EYES: Optional[np.ndarray] = None
_CACHED_EYE_MASK: Optional[np.ndarray] = None
_CACHED_DIST_MAP: Optional[np.ndarray] = None


def _load_helmet_data() -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    global _CACHED_DARK_EYES, _CACHED_LIT_EYES, _CACHED_EYE_MASK, _CACHED_DIST_MAP
    if _CACHED_LIT_EYES is not None:
        return _CACHED_DARK_EYES, _CACHED_LIT_EYES, _CACHED_EYE_MASK, _CACHED_DIST_MAP
    if not _HELMET_ASSET.exists():
        return None

    rgba = cv2.imread(str(_HELMET_ASSET), cv2.IMREAD_UNCHANGED)
    if rgba is None or rgba.shape[2] != 4:
        return None

    h, w = rgba.shape[:2]

    # Identify the glowing cyan eye-slit pixels so we can keep them DARK during assembly
    # and dramatically ignite them at Stage 5!
    b, g, r, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    eye_mask = ((b.astype(int) > 195) & (g.astype(int) > 190) & (a > 128)).astype(np.uint8) * 255
    eye_mask = cv2.dilate(eye_mask, np.ones((3, 3), np.uint8), iterations=1)

    dark_rgba = rgba.copy()
    # Replace glowing eyes with dark smoked-glass titanium slits before power-on
    dark_rgba[:, :, 0] = np.where(eye_mask > 0, 28, dark_rgba[:, :, 0])
    dark_rgba[:, :, 1] = np.where(eye_mask > 0, 24, dark_rgba[:, :, 1])
    dark_rgba[:, :, 2] = np.where(eye_mask > 0, 20, dark_rgba[:, :, 2])

    # Build a smooth normalized step-by-step nanotech assembly arrival map [0.0 .. 1.0]:
    # 0.00 - 0.25: Chin & lower jaw (bottom center outward)
    # 0.25 - 0.55: Left & right cheek/temple shells sweeping upward along edges
    # 0.55 - 0.78: Upper crimson dome sweeping over the top of the head/hair
    # 0.78 - 0.96: Central brushed-gold faceplate closing inward from brow & cheeks
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / float(w)) - 0.5   # -0.5 .. +0.5
    ny = yy / float(h)           # 0.0 (top) .. 1.0 (bottom)

    # Bottom-up progression + edges-before-center (so jaw -> sides -> crown -> faceplate!)
    bottom_up = 1.0 - ny                       # 0 at chin, 1 at top
    center_delay = np.clip(1.0 - (np.abs(nx) / 0.36), 0.0, 1.0)
    # Central face region (brow to nose) arrives last like the closing faceplate
    face_zone = np.exp(-((nx / 0.28) ** 2 + ((ny - 0.44) / 0.22) ** 2))

    # Subtle hexagonal/mechanical ripple texture on the nanotech wavefront
    hex_ripple = 0.025 * np.sin(xx * 0.22 + yy * 0.14) * np.cos(xx * 0.18 - yy * 0.20)

    arrival = 0.52 * bottom_up + 0.18 * center_delay + 0.32 * face_zone + hex_ripple
    # Normalize strictly to [0.0, 0.92] so 0.92..1.0 is pure eye-slit ignition!
    a_min, a_max = float(arrival.min()), float(arrival.max())
    arrival = ((arrival - a_min) / max(a_max - a_min, 1e-4)) * 0.88

    _CACHED_DARK_EYES = dark_rgba
    _CACHED_LIT_EYES = rgba
    _CACHED_EYE_MASK = eye_mask
    _CACHED_DIST_MAP = arrival.astype(np.float32)
    return _CACHED_DARK_EYES, _CACHED_LIT_EYES, _CACHED_EYE_MASK, _CACHED_DIST_MAP


def _compute_full_helmet_quad(face_landmarks, w: int, h: int) -> np.ndarray:
    """Compute 4-point 3D perspective quad that fully encloses the head & hair."""
    lm = face_landmarks.landmark
    forehead = np.array([lm[10].x * w, lm[10].y * h], dtype=np.float32)
    chin = np.array([lm[152].x * w, lm[152].y * h], dtype=np.float32)
    left_cheek = np.array([lm[234].x * w, lm[234].y * h], dtype=np.float32)
    right_cheek = np.array([lm[454].x * w, lm[454].y * h], dtype=np.float32)

    up_vec = forehead - chin
    side_vec = right_cheek - left_cheek

    # Generous crown expansion (+0.45) covers hair completely like a real full helmet!
    top_pt = forehead + up_vec * 0.45
    bot_pt = chin - up_vec * 0.10
    left_pt = left_cheek - side_vec * 0.22
    right_pt = right_cheek + side_vec * 0.22

    # Align helmet eyes smoothly with user's eye line
    eye_mid = np.array(
        [0.5 * (lm[33].x + lm[263].x) * w, 0.5 * (lm[33].y + lm[263].y) * h],
        dtype=np.float32,
    )
    quad_mid = 0.5 * (top_pt + bot_pt)
    shift = (eye_mid - quad_mid) * 0.18
    return np.array([top_pt + shift, right_pt + shift, bot_pt + shift, left_pt + shift], dtype=np.float32)


def draw_ironman_face_mask(frame: np.ndarray, face_landmarks, progress: float = 1.0) -> None:
    """Render step-by-step nanotech + mechanical Iron Man Mark 85 helmet onto the tracked face."""
    data = _load_helmet_data()
    if data is None:
        return
    dark_rgba, lit_rgba, eye_mask, arrival = data
    th, tw = lit_rgba.shape[:2]

    p = max(0.0, min(1.0, progress))

    # Pick base texture: dark eyes while assembling (< 0.88), glowing eyes as they power up (0.88 -> 1.0)
    if p < 0.88:
        tex = dark_rgba.copy()
        eye_power = 0.0
    elif p < 1.0:
        eye_power = (p - 0.88) / 0.12
        tex = cv2.addWeighted(lit_rgba, eye_power, dark_rgba, 1.0 - eye_power, 0)
    else:
        tex = lit_rgba
        eye_power = 1.0

    # Apply progressive nanotech assembly mask + glowing cyan leading wavefront during 0.0 -> 0.90
    if p < 0.92:
        # Smoothly reveal armor wherever arrival <= p
        wave_width = 0.055
        reveal = np.clip((p - arrival) / wave_width, 0.0, 1.0)
        # Bright glowing cyan nanotech edge right along the assembling boundary!
        edge = np.exp(-(((p - arrival) / 0.022) ** 2))

        tex = tex.copy()
        # Tint the active nanotech assembly seam bright electric cyan/white
        e3 = edge[:, :, None]
        cyan_glow = np.array([255.0, 235.0, 95.0], dtype=np.float32)
        tex[:, :, :3] = np.clip(
            tex[:, :, :3].astype(np.float32) * (1.0 - e3 * 0.75) + cyan_glow * (e3 * 1.15),
            0,
            255,
        ).astype(np.uint8)
        tex[:, :, 3] = np.clip(tex[:, :, 3].astype(np.float32) * reveal, 0, 255).astype(np.uint8)

    # Subtle ambient lighting adaptation so armor blends naturally into the room
    room_luma = float(np.mean(frame))
    gain = max(0.78, min(1.18, room_luma / 115.0))
    if abs(gain - 1.0) > 0.04:
        tex = tex.copy()
        tex[:, :, :3] = np.clip(tex[:, :, :3].astype(np.float32) * gain, 0, 255).astype(np.uint8)

    # 3D Perspective Homography warp onto the user's head
    src_quad = np.array(
        [
            [tw * 0.50, th * 0.02],
            [tw * 0.98, th * 0.50],
            [tw * 0.50, th * 0.98],
            [tw * 0.02, th * 0.50],
        ],
        dtype=np.float32,
    )
    dst_quad = _compute_full_helmet_quad(face_landmarks, frame.shape[1], frame.shape[0])

    h, w = frame.shape[:2]
    M = cv2.getPerspectiveTransform(src_quad, dst_quad)
    warped = cv2.warpPerspective(
        tex,
        M,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )

    alpha = warped[:, :, 3].astype(np.float32) / 255.0
    a3 = alpha[:, :, None]
    frame[:] = np.clip(
        warped[:, :, :3].astype(np.float32) * a3 + frame.astype(np.float32) * (1.0 - a3),
        0,
        255,
    ).astype(np.uint8)

    # Stage 5: Dramatic cyan eye-ignition bloom burst right when eyes turn on (0.88 -> 1.0)
    if 0.88 <= p < 1.0:
        warped_eyes = cv2.warpPerspective(eye_mask, M, (w, h), flags=cv2.INTER_LINEAR)
        bloom = np.zeros_like(frame)
        bloom[warped_eyes > 40] = (255, 240, 120)
        bloom = cv2.GaussianBlur(bloom, (31, 31), 0)
        pulse = math.sin(eye_power * math.pi)
        cv2.addWeighted(frame, 1.0, bloom, 0.85 * pulse, 0, frame)
