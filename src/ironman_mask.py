"""7-Stage Sequential Mechanical Iron Man Mark 85 Helmet Assembly (Hollywood Suit-Up).

Follows the exact chronological order — NO instant appearance, NO liquid-metal morphing,
NO simultaneous attachment. Every metallic component physically flies in from off-screen,
rotates in mid-air with a dynamic 3D drop shadow, and mechanically snaps into place:

  Stage 1 (0.00 - 0.65s): Left & Right Side Temple Armour fly in from sides
  Stage 2 (0.65 - 1.30s): Left & Right Curved Cheek Plates fly in & lock to temples
  Stage 3 (1.30 - 2.05s): Chin Plate attaches first, then Left & Right Jaw Sections
  Stage 4 (2.05 - 2.65s): Central Forehead Plate flies in from above & rotates into lock
  Stage 5 (2.65 - 3.30s): Top Head Crown Panels (Left, Right, Center) fly in sequentially
  Stage 6 (3.30 - 4.25s): Iconic Gold Faceplate descends slowly, pauses, then snap-locks
  Stage 7 (4.25 - 4.90s): Brief stillness -> Simultaneous blue-white LED Eye Ignition
                          with realistic cyan reflection across the gold faceplate!
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from .config import ROOT_DIR

_HELMET_ASSET = ROOT_DIR / "assets" / "ironman_helmet.png"
TOTAL_SUITUP_SEC = 4.90


@dataclass(frozen=True)
class ArmorPieceSpec:
    name: str
    t_start: float
    t_end: float
    start_dx: float       # normalized head-width offset at flight start
    start_dy: float       # normalized head-height offset at flight start
    start_angle: float    # degrees of mid-air rotation at flight start
    start_scale: float    # slight perspective scale when flying in
    pause_mid: bool = False  # Stage 6 dramatic pause before final mechanical lock


# Strict chronological 7-stage sequence (every piece has its own flight path & lock time)
_ASSEMBLY_SPECS: Tuple[ArmorPieceSpec, ...] = (
    # STAGE 1 - Side Head Armour (Left then Right temple panels)
    ArmorPieceSpec("temple_l", 0.00, 0.55, -1.65, -0.15, -38.0, 1.28),
    ArmorPieceSpec("temple_r", 0.12, 0.65,  1.65, -0.15,  38.0, 1.28),
    # STAGE 2 - Cheek Armour (Left & Right curved cheek plates)
    ArmorPieceSpec("cheek_l",  0.65, 1.20, -1.55,  0.35, -28.0, 1.22),
    ArmorPieceSpec("cheek_r",  0.75, 1.30,  1.55,  0.35,  28.0, 1.22),
    # STAGE 3 - Jaw & Chin Assembly (Chin first, then Left & Right jaw sections)
    ArmorPieceSpec("chin",     1.30, 1.72,  0.00,  1.45,  12.0, 1.24),
    ArmorPieceSpec("jaw_l",    1.58, 2.00, -1.25,  0.95, -24.0, 1.18),
    ArmorPieceSpec("jaw_r",    1.65, 2.05,  1.25,  0.95,  24.0, 1.18),
    # STAGE 4 - Forehead Armour (Central red forehead plate from above)
    ArmorPieceSpec("forehead", 2.05, 2.65,  0.08, -1.55, -22.0, 1.25),
    # STAGE 5 - Top Head Armour (3 crown panels flying in individually)
    ArmorPieceSpec("crown_l",  2.65, 3.05, -0.95, -1.50, -32.0, 1.22),
    ArmorPieceSpec("crown_r",  2.78, 3.18,  0.95, -1.50,  32.0, 1.22),
    ArmorPieceSpec("crown_c",  2.92, 3.30,  0.00, -1.60,  15.0, 1.20),
    # STAGE 6 - Final Face Mask (slow descent -> brief pause -> powerful mechanical lock)
    ArmorPieceSpec("faceplate", 3.30, 4.25, 0.00, -1.35,   0.0, 1.14, pause_mid=True),
)

_CACHED_DARK: Optional[np.ndarray] = None
_CACHED_LIT: Optional[np.ndarray] = None
_CACHED_EYE_MASK: Optional[np.ndarray] = None
_CACHED_PIECES: Optional[Dict[str, Tuple[np.ndarray, Tuple[float, float]]]] = None


def _load_segmented_helmet():
    """Load the photorealistic 3D Mark 85 helmet and segment it into 12 mechanical armor plates."""
    global _CACHED_DARK, _CACHED_LIT, _CACHED_EYE_MASK, _CACHED_PIECES
    if _CACHED_PIECES is not None:
        return _CACHED_DARK, _CACHED_LIT, _CACHED_EYE_MASK, _CACHED_PIECES
    if not _HELMET_ASSET.exists():
        return None

    rgba = cv2.imread(str(_HELMET_ASSET), cv2.IMREAD_UNCHANGED)
    if rgba is None or rgba.shape[2] != 4:
        return None

    h, w = rgba.shape[:2]
    b, g, r, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]

    # Identify glowing blue-white eye lenses so they stay DARK during Stages 1-6
    eye_mask = ((b.astype(int) > 195) & (g.astype(int) > 190) & (a > 128)).astype(np.uint8) * 255
    eye_mask = cv2.dilate(eye_mask, np.ones((3, 3), np.uint8), iterations=1)

    dark_rgba = rgba.copy()
    dark_rgba[:, :, 0] = np.where(eye_mask > 0, 22, dark_rgba[:, :, 0])
    dark_rgba[:, :, 1] = np.where(eye_mask > 0, 20, dark_rgba[:, :, 1])
    dark_rgba[:, :, 2] = np.where(eye_mask > 0, 18, dark_rgba[:, :, 2])

    # Segment the helmet cleanly into non-overlapping mechanical armor plates
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = xx / float(w)
    ny = yy / float(h)

    # Color helper: detect brushed-gold faceplate pixels vs crimson titanium shell
    is_gold = (r.astype(int) > 115) & (g.astype(int) > 90) & ((r.astype(int) - b.astype(int)) > 30)
    is_eye = eye_mask > 0

    # Stage 5: Top crown (3 panels above ny < 0.17)
    crown_l = (ny < 0.17) & (nx < 0.37)
    crown_r = (ny < 0.17) & (nx > 0.63)
    crown_c = (ny < 0.17) & (~crown_l) & (~crown_r)

    # Stage 4: Central red forehead plate (0.17 <= ny < 0.34, center crimson island)
    forehead = (ny >= 0.17) & (ny < 0.35) & (nx >= 0.34) & (nx <= 0.66) & (~is_gold)

    # Stage 1: Side head / temple armor (left & right outer crimson shells)
    temple_l = (ny >= 0.17) & (ny < 0.56) & (nx < 0.24) & (~is_gold)
    temple_r = (ny >= 0.17) & (ny < 0.56) & (nx > 0.76) & (~is_gold)

    # Stage 2: Curved cheek armor (lower-side crimson shells)
    cheek_l = (ny >= 0.56) & (ny < 0.80) & (nx < 0.28) & (~is_gold)
    cheek_r = (ny >= 0.56) & (ny < 0.80) & (nx > 0.72) & (~is_gold)

    # Stage 3: Chin plate (bottom center) + Left/Right jaw sections
    chin = (ny >= 0.82) & (nx >= 0.34) & (nx <= 0.66)
    jaw_l = (ny >= 0.76) & (nx < 0.34) & (~cheek_l)
    jaw_r = (ny >= 0.76) & (nx > 0.66) & (~cheek_r)
    # Include lower gold chin-trim in jaw/chin
    jaw_l = jaw_l | ((ny >= 0.80) & (nx < 0.34))
    jaw_r = jaw_r | ((ny >= 0.80) & (nx > 0.66))

    # Stage 6: Iconic Final Face Mask (everything remaining: brushed-gold faceplate + dark eye slits!)
    assigned = (
        crown_l | crown_r | crown_c | forehead | temple_l | temple_r | cheek_l | cheek_r | chin | jaw_l | jaw_r
    )
    faceplate = (~assigned) | is_eye

    raw_masks = {
        "temple_l": temple_l,
        "temple_r": temple_r,
        "cheek_l": cheek_l,
        "cheek_r": cheek_r,
        "chin": chin,
        "jaw_l": jaw_l,
        "jaw_r": jaw_r,
        "forehead": forehead,
        "crown_l": crown_l,
        "crown_r": crown_r,
        "crown_c": crown_c,
        "faceplate": faceplate,
    }

    pieces: Dict[str, Tuple[np.ndarray, Tuple[float, float]]] = {}
    for name, mask in raw_masks.items():
        part = dark_rgba.copy()
        # Slightly feather mask boundary (1px) so locked seams look razor-clean
        m_u8 = np.where(mask, dark_rgba[:, :, 3], 0).astype(np.uint8)
        part[:, :, 3] = m_u8
        ys, xs = np.where(m_u8 > 30)
        if len(xs) > 0:
            pivot = (float(xs.mean()), float(ys.mean()))
        else:
            pivot = (w * 0.5, h * 0.5)
        pieces[name] = (part, pivot)

    _CACHED_DARK = dark_rgba
    _CACHED_LIT = rgba
    _CACHED_EYE_MASK = eye_mask
    _CACHED_PIECES = pieces
    return _CACHED_DARK, _CACHED_LIT, _CACHED_EYE_MASK, _CACHED_PIECES


def _compute_full_helmet_quad(face_landmarks, w: int, h: int) -> np.ndarray:
    """Compute a rigid, distortion-free 3D-oriented rectangle [top, right, bottom, left].

    Uses head center, inter-ocular roll angle, and rigid aspect ratio with clamped
    yaw foreshortening so turning left/right/up/down NEVER stretches or explodes the helmet!
    """
    lm = face_landmarks.landmark
    forehead = np.array([lm[10].x * w, lm[10].y * h], dtype=np.float32)
    chin = np.array([lm[152].x * w, lm[152].y * h], dtype=np.float32)
    left_eye = np.array([lm[33].x * w, lm[33].y * h], dtype=np.float32)
    right_eye = np.array([lm[263].x * w, lm[263].y * h], dtype=np.float32)
    left_cheek = np.array([lm[234].x * w, lm[234].y * h], dtype=np.float32)
    right_cheek = np.array([lm[454].x * w, lm[454].y * h], dtype=np.float32)

    # Rigid head height & roll angle from forehead->chin axis
    axis_y = chin - forehead
    face_h = max(float(np.linalg.norm(axis_y)), 20.0)
    uy = axis_y / face_h                   # unit vector pointing DOWN along face
    ux = np.array([uy[1], -uy[0]], dtype=np.float32)  # exact perpendicular RIGHT unit vector
    if float(np.dot(ux, right_eye - left_eye)) < 0:
        ux = -ux

    # Rigid helmet dimensions (matches 336x512 aspect ratio = 0.656, slight clamped yaw squeeze)
    helmet_h = face_h * 1.56
    raw_cheek_w = float(np.linalg.norm(right_cheek - left_cheek))
    yaw_squeeze = max(0.78, min(1.05, raw_cheek_w / max(face_h * 0.82, 1.0)))
    helmet_w = helmet_h * 0.68 * yaw_squeeze

    # Center anchored cleanly between eyes & nose so crown covers hair and chin covers jaw
    eye_mid = 0.5 * (left_eye + right_eye)
    center = eye_mid + uy * (helmet_h * 0.03)

    top_pt = center - uy * (helmet_h * 0.50)
    bot_pt = center + uy * (helmet_h * 0.50)
    left_pt = center - ux * (helmet_w * 0.50)
    right_pt = center + ux * (helmet_w * 0.50)
    return np.array([top_pt, right_pt, bot_pt, left_pt], dtype=np.float32)


def _piece_progress(elapsed: float, spec: ArmorPieceSpec) -> float:
    """Return eased flight progress [0..1] with mechanical pause + lock bounce for Stage 6."""
    if elapsed <= spec.t_start:
        return 0.0
    if elapsed >= spec.t_end:
        return 1.0
    u = (elapsed - spec.t_start) / max(spec.t_end - spec.t_start, 1e-4)

    if spec.pause_mid:
        # Stage 6 Faceplate: 0..0.50 slow descent to 82% -> 0.50..0.72 brief dramatic pause -> 0.72..1.0 powerful snap lock!
        if u < 0.50:
            t = u / 0.50
            return 0.82 * (1.0 - (1.0 - t) ** 2.2)
        elif u < 0.72:
            return 0.82
        else:
            t = (u - 0.72) / 0.28
            # Fast mechanical slam-lock
            return 0.82 + 0.18 * (t ** 2.4)

    # Smooth cubic ease-out for flying plates approaching & locking
    return 1.0 - (1.0 - u) ** 3


def _blend_rgba_with_shadow(
    frame: np.ndarray,
    warped_rgba: np.ndarray,
    shadow_offset: int = 0,
    shadow_strength: float = 0.0,
) -> None:
    alpha = warped_rgba[:, :, 3].astype(np.float32) / 255.0
    if float(alpha.max()) < 0.01:
        return

    # Cast realistic 3D depth drop shadow while piece is flying above the head
    if shadow_offset > 0 and shadow_strength > 0.02:
        h, w = frame.shape[:2]
        M_sh = np.float32([[1, 0, shadow_offset], [0, 1, shadow_offset]])
        sh_a = cv2.warpAffine(alpha, M_sh, (w, h))
        sh_a = cv2.GaussianBlur(sh_a, (15, 15), 0)
        dark_factor = 1.0 - (sh_a * shadow_strength)[:, :, None]
        frame[:] = np.clip(frame.astype(np.float32) * dark_factor, 0, 255).astype(np.uint8)

    a3 = alpha[:, :, None]
    frame[:] = np.clip(
        warped_rgba[:, :, :3].astype(np.float32) * a3 + frame.astype(np.float32) * (1.0 - a3),
        0,
        255,
    ).astype(np.uint8)


def draw_ironman_face_mask(frame: np.ndarray, face_landmarks, elapsed_sec: float = 5.0) -> None:
    """Render the exact 7-stage mechanical Iron Man Mark 85 helmet assembly onto the tracked face."""
    loaded = _load_segmented_helmet()
    if loaded is None:
        return
    dark_rgba, lit_rgba, eye_mask, pieces = loaded
    th, tw = lit_rgba.shape[:2]
    h, w = frame.shape[:2]

    src_quad = np.array(
        [
            [tw * 0.50, th * 0.02],
            [tw * 0.98, th * 0.50],
            [tw * 0.50, th * 0.98],
            [tw * 0.02, th * 0.50],
        ],
        dtype=np.float32,
    )
    dst_quad = _compute_full_helmet_quad(face_landmarks, w, h)
    head_w = float(np.linalg.norm(dst_quad[1] - dst_quad[3]))
    head_h = float(np.linalg.norm(dst_quad[2] - dst_quad[0]))

    # Subtle ambient lighting match
    room_luma = float(np.mean(frame))
    gain = max(0.80, min(1.16, room_luma / 115.0))

    # --- FINAL LOCKED STATE (Stage 7 complete, elapsed >= 4.90s) ---
    if elapsed_sec >= TOTAL_SUITUP_SEC:
        tex = lit_rgba
        if abs(gain - 1.0) > 0.04:
            tex = tex.copy()
            tex[:, :, :3] = np.clip(tex[:, :, :3].astype(np.float32) * gain, 0, 255).astype(np.uint8)
        M = cv2.getPerspectiveTransform(src_quad, dst_quad)
        warped = cv2.warpPerspective(
            tex, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)
        )
        _blend_rgba_with_shadow(frame, warped)
        return

    # --- STAGE 7 (4.25s -> 4.90s): Brief Stillness (4.25-4.50s) -> Simultaneous Blue-White Eye Ignition ---
    if elapsed_sec >= 4.25:
        if elapsed_sec < 4.50:
            eye_power = 0.0
            tex = dark_rgba
        else:
            eye_power = min(1.0, (elapsed_sec - 4.50) / 0.40)
            tex = cv2.addWeighted(lit_rgba, eye_power, dark_rgba, 1.0 - eye_power, 0)

        if abs(gain - 1.0) > 0.04:
            tex = tex.copy()
            tex[:, :, :3] = np.clip(tex[:, :, :3].astype(np.float32) * gain, 0, 255).astype(np.uint8)

        M = cv2.getPerspectiveTransform(src_quad, dst_quad)
        warped = cv2.warpPerspective(
            tex, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)
        )
        _blend_rgba_with_shadow(frame, warped)

        # Intense progressive blue-white LED eye bloom + realistic reflection on gold cheekbones
        if eye_power > 0.01:
            warped_eyes = cv2.warpPerspective(eye_mask, M, (w, h), flags=cv2.INTER_LINEAR)
            bloom = np.zeros_like(frame)
            bloom[warped_eyes > 40] = (255, 240, 140)
            bloom = cv2.GaussianBlur(bloom, (35, 35), 0)
            cv2.addWeighted(frame, 1.0, bloom, 0.90 * eye_power, 0, frame)
        return

    # --- STAGES 1 to 6 (0.00s -> 4.25s): Sequential Mechanical Fly-In & Locking ---
    M_base = cv2.getPerspectiveTransform(src_quad, dst_quad)

    for spec in _ASSEMBLY_SPECS:
        if elapsed_sec < spec.t_start:
            continue

        part_rgba, (px, py) = pieces[spec.name]
        p = _piece_progress(elapsed_sec, spec)
        rem = 1.0 - p

        # Mechanical lock recoil micro-bounce right after locking (first 90ms after t_end)
        recoil_y = 0.0
        if elapsed_sec >= spec.t_end and (elapsed_sec - spec.t_end) < 0.09:
            rb = (elapsed_sec - spec.t_end) / 0.09
            amp = 5.0 if spec.name == "faceplate" else 2.5
            recoil_y = math.sin(rb * math.pi) * amp

        # Mid-air rotation + slight scale around the piece's own pivot in texture space
        angle = spec.start_angle * rem
        scale = 1.0 + (spec.start_scale - 1.0) * rem
        if abs(angle) > 0.2 or abs(scale - 1.0) > 0.01:
            R = cv2.getRotationMatrix2D((px, py), angle, scale)
            rot_part = cv2.warpAffine(
                part_rgba, R, (tw, th), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)
            )
        else:
            rot_part = part_rgba

        # Apply subtle lighting gain
        if abs(gain - 1.0) > 0.04:
            rot_part = rot_part.copy()
            rot_part[:, :, :3] = np.clip(rot_part[:, :, :3].astype(np.float32) * gain, 0, 255).astype(np.uint8)

        # Flight path offset in screen pixels
        dx_px = spec.start_dx * head_w * rem
        dy_px = spec.start_dy * head_h * rem + recoil_y

        if abs(dx_px) > 0.5 or abs(dy_px) > 0.5:
            shifted_dst = dst_quad + np.array([dx_px, dy_px], dtype=np.float32)
            M = cv2.getPerspectiveTransform(src_quad, shifted_dst)
        else:
            M = M_base

        warped = cv2.warpPerspective(
            rot_part, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)
        )

        # Dynamic 3D drop shadow shrinks as piece physically lands on head
        sh_off = int(round(rem * 16.0))
        sh_str = rem * 0.45
        _blend_rgba_with_shadow(frame, warped, shadow_offset=sh_off, shadow_strength=sh_str)
