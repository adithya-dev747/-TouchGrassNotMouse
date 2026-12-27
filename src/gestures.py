"""High-precision 3D joint-angle gesture recognition engine.

Upgrades over basic 2D landmark heuristics:
1. 3D Bone-Angle Curl Geometry: measures actual PIP/DIP joint angles using 3D
   dot products — invariant to hand size, camera distance, and pitch/tilt.
2. Per-Finger Schmitt-Trigger Hysteresis: each finger has separate extend/curl
   thresholds so relaxed fingers never flicker True/False frame-to-frame.
3. 3D Scale-Invariant Pinch Ratio + Velocity Guard: prevents false clicks from
   2D overlap or fast hand movement.
4. 5-Frame Sliding-Window Majority Vote + Mode Debounce: eliminates single-frame
   misclassification and guarantees ZERO gesture coexistence.
5. Knuckle-Anchored Pointer (landmark 5) + Smooth Anchor-Joystick Scrolling.
"""

from __future__ import annotations

import math
from collections import Counter, deque
from dataclasses import dataclass
from enum import Enum
from typing import Deque, Dict, Optional, Tuple

from .config import Config
from .filters import OneEuroFilter, Point2DFilter, apply_deadzone_and_accel
from .win_input import WindowsInput


class GestureMode(str, Enum):
    NEUTRAL = "NEUTRAL"
    POINTER = "POINTER"
    PINCH = "PINCH"
    RIGHT_PINCH = "RIGHT_PINCH"
    SCROLL = "SCROLL"
    FIST = "FIST"


@dataclass
class GestureResult:
    label: str = "IDLE"
    wake_triggered: bool = False
    pause_triggered: bool = False


class GestureEngine:
    """Translates verified owner hand landmarks into clean, non-overlapping Windows actions."""

    def __init__(self, config: Config, win_input: WindowsInput) -> None:
        self.config = config
        self.win_input = win_input

        self.cursor_filter = Point2DFilter(
            min_cutoff=config.one_euro_min_cutoff,
            beta=config.one_euro_beta,
            d_cutoff=config.one_euro_d_cutoff,
        )
        self.scroll_filter = OneEuroFilter(min_cutoff=2.2, beta=0.08, d_cutoff=1.0)

        # Per-finger hysteresis memory: [thumb, index, middle, ring, pinky]
        self._finger_ext = [False, False, False, False, False]

        # 5-frame majority vote buffer for ultra-stable pose classification
        self._vote_window: Deque[GestureMode] = deque(maxlen=5)

        # Exclusive gesture mode + debounce
        self._mode: GestureMode = GestureMode.NEUTRAL
        self._pending_mode: Optional[GestureMode] = None
        self._pending_since: float = 0.0

        # Pointer tracking & palm velocity guard
        self._prev_ptr: Optional[Tuple[float, float, float]] = None  # (x, y, t)
        self._prev_palm: Optional[Tuple[float, float, float]] = None  # (x, y, t)

        # Smooth anchor-joystick scroll state
        self._scroll_anchor_y: Optional[float] = None
        self._scroll_accum: float = 0.0
        self._last_scroll_ts: float = 0.0

        # Left pinch (click / drag)
        self._left_pinch_start: float = 0.0
        self._left_dragging: bool = False
        self._cursor_freeze_until: float = 0.0

        # Right pinch
        self._right_pinch_start: float = 0.0
        self._right_click_fired: bool = False
        self._last_right_click_ts: float = 0.0

        # Wake / Pause holds
        self._palm_hold_start: Optional[float] = None
        self._fist_hold_start: Optional[float] = None

        # Short visual feedback flash for HUD
        self._flash_label: str = ""
        self._flash_until: float = 0.0

        # Live telemetry for debug preview
        self.debug_info: Dict[str, object] = {
            "fingers": [False, False, False, False, False],
            "left_r": 1.0,
            "right_r": 1.0,
            "mode": "NEUTRAL",
        }

    def reset_tracking(self) -> None:
        self.cursor_filter.reset()
        self.scroll_filter.reset()
        self._finger_ext = [False, False, False, False, False]
        self._vote_window.clear()
        self._mode = GestureMode.NEUTRAL
        self._pending_mode = None
        self._prev_ptr = None
        self._prev_palm = None
        self._scroll_anchor_y = None
        self._scroll_accum = 0.0
        self._left_dragging = False
        self._right_click_fired = False
        self.win_input.release_all()

    def reset_hold_timers(self) -> None:
        self._palm_hold_start = None
        self._fist_hold_start = None

    @staticmethod
    def _dist3d(a, b, z_weight: float = 0.5) -> float:
        dz = (getattr(a, "z", 0.0) - getattr(b, "z", 0.0)) * z_weight
        return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + dz ** 2)

    @staticmethod
    def _bone_cos(a, b, c) -> float:
        """Cosine of angle between bone (a->b) and bone (b->c) in 3D.

        +1.0 = completely straight finger (0 deg bend)
         0.0 = 90 deg bend
        -1.0 = folded back 180 deg
        """
        v1x = b.x - a.x
        v1y = b.y - a.y
        v1z = (getattr(b, "z", 0.0) - getattr(a, "z", 0.0)) * 0.6
        v2x = c.x - b.x
        v2y = c.y - b.y
        v2z = (getattr(c, "z", 0.0) - getattr(b, "z", 0.0)) * 0.6
        n1 = math.sqrt(v1x * v1x + v1y * v1y + v1z * v1z)
        n2 = math.sqrt(v2x * v2x + v2y * v2y + v2z * v2z)
        if n1 < 1e-5 or n2 < 1e-5:
            return 0.0
        return (v1x * v2x + v1y * v2y + v1z * v2z) / (n1 * n2)

    def _update_finger_states(self, hand_landmarks) -> Tuple[bool, bool, bool, bool, bool]:
        """Compute 3D joint-angle straightness with per-finger Schmitt hysteresis."""
        lm = hand_landmarks.landmark
        wrist = lm[0]

        # Thumb: angle at IP joint + distance from pinky MCP
        thumb_cos = self._bone_cos(lm[2], lm[3], lm[4])
        d_tip_p = self._dist3d(lm[4], lm[17], z_weight=0.3)
        d_ip_p = self._dist3d(lm[3], lm[17], z_weight=0.3)
        if self._finger_ext[0]:
            self._finger_ext[0] = (thumb_cos > 0.45) and (d_tip_p > d_ip_p * 1.03)
        else:
            self._finger_ext[0] = (thumb_cos > 0.62) and (d_tip_p > d_ip_p * 1.12)

        # Index, Middle, Ring, Pinky: (MCP, PIP, DIP, TIP)
        finger_joints = (
            (5, 6, 7, 8),
            (9, 10, 11, 12),
            (13, 14, 15, 16),
            (17, 18, 19, 20),
        )
        for idx, (mcp, pip, dip, tip) in enumerate(finger_joints, start=1):
            c_pip = self._bone_cos(lm[mcp], lm[pip], lm[dip])
            c_dip = self._bone_cos(lm[pip], lm[dip], lm[tip])
            straightness = 0.60 * c_pip + 0.40 * c_dip

            d_tip = self._dist3d(wrist, lm[tip], z_weight=0.3)
            d_pip = self._dist3d(wrist, lm[pip], z_weight=0.3)
            ratio = d_tip / max(d_pip, 1e-4)

            if self._finger_ext[idx]:
                # Stay extended until clearly curled (hysteresis lower bound)
                self._finger_ext[idx] = (straightness > 0.50) and (ratio > 1.01)
            else:
                # Require clearly straight finger to become extended (hysteresis upper bound)
                self._finger_ext[idx] = (straightness > 0.72) and (ratio > 1.07)

        return (
            self._finger_ext[0],
            self._finger_ext[1],
            self._finger_ext[2],
            self._finger_ext[3],
            self._finger_ext[4],
        )

    def _pinch_ratio_3d(self, hand_landmarks, tip_a: int, tip_b: int) -> float:
        lm = hand_landmarks.landmark
        palm_scale = max(self._dist3d(lm[0], lm[9], z_weight=0.4), 1e-4)
        return self._dist3d(lm[tip_a], lm[tip_b], z_weight=0.45) / palm_scale

    def _palm_speed(self, hand_landmarks, now: float) -> float:
        mcp = hand_landmarks.landmark[9]
        if self._prev_palm is None:
            self._prev_palm = (mcp.x, mcp.y, now)
            return 0.0
        px, py, pt = self._prev_palm
        dt = max(now - pt, 1e-3)
        spd = math.hypot(mcp.x - px, mcp.y - py) / dt
        self._prev_palm = (mcp.x, mcp.y, now)
        return spd

    def check_wake_pose(self, hand_landmarks, now: float) -> Tuple[bool, float]:
        thumb, index, middle, ring, pinky = self._update_finger_states(hand_landmarks)
        if thumb and index and middle and ring and pinky:
            if self._palm_hold_start is None:
                self._palm_hold_start = now
            held = now - self._palm_hold_start
            progress = min(1.0, held / max(self.config.wake_hold_sec, 0.1))
            if held >= self.config.wake_hold_sec:
                self._palm_hold_start = None
                return True, 1.0
            return False, progress
        self._palm_hold_start = None
        return False, 0.0

    def _classify_raw_mode(self, hand_landmarks, palm_speed: float) -> GestureMode:
        """Classify current frame into a SINGLE mutually-exclusive candidate mode."""
        thumb, index, middle, ring, pinky = self._update_finger_states(hand_landmarks)
        left_r = self._pinch_ratio_3d(hand_landmarks, 4, 8)
        right_r = self._pinch_ratio_3d(hand_landmarks, 4, 12)

        self.debug_info["fingers"] = [thumb, index, middle, ring, pinky]
        self.debug_info["left_r"] = round(left_r, 2)
        self.debug_info["right_r"] = round(right_r, 2)

        # Hysteresis when ALREADY in PINCH
        if self._mode == GestureMode.PINCH:
            if left_r <= self.config.pinch_release_threshold:
                return GestureMode.PINCH

        # Hysteresis when ALREADY in SCROLL
        if self._mode == GestureMode.SCROLL:
            if index and middle and (not ring) and (not pinky):
                return GestureMode.SCROLL

        # 1. Open Palm (4 or 5 fingers straight) = NEUTRAL
        if index and middle and ring and pinky:
            return GestureMode.NEUTRAL

        # 2. Three Fingers Up (Index + Middle + Ring straight, Pinky curled) = RIGHT CLICK
        if index and middle and ring and (not pinky):
            return GestureMode.RIGHT_PINCH

        # 3. Two Fingers Up (Index + Middle straight, Ring + Pinky curled) = SMOOTH SCROLL
        if index and middle and (not ring) and (not pinky):
            return GestureMode.SCROLL

        # 4. Left Pinch: Thumb + Index touching, Middle/Ring/Pinky curled, not whipping hand fast
        if (
            left_r < self.config.pinch_press_threshold
            and (not middle)
            and (not ring)
            and (not pinky)
            and palm_speed < 1.8
        ):
            return GestureMode.PINCH

        # 5. Pointer Pose: ONLY Index straight (Middle, Ring, Pinky curled)
        if index and (not middle) and (not ring) and (not pinky):
            return GestureMode.POINTER

        # 6. Closed Fist: All 4 fingers clearly curled & thumb not pinching index
        if (
            (not index)
            and (not middle)
            and (not ring)
            and (not pinky)
            and left_r > self.config.pinch_press_threshold * 1.15
        ):
            return GestureMode.FIST

        return GestureMode.NEUTRAL

    def _voted_mode(self, raw_mode: GestureMode) -> GestureMode:
        """5-frame sliding-window majority vote (bypassed on instant pinch release)."""
        if self._mode == GestureMode.PINCH and raw_mode != GestureMode.PINCH:
            self._vote_window.clear()
            self._vote_window.append(raw_mode)
            return raw_mode
        if self._mode == GestureMode.RIGHT_PINCH and raw_mode != GestureMode.RIGHT_PINCH:
            self._vote_window.clear()
            self._vote_window.append(raw_mode)
            return raw_mode

        self._vote_window.append(raw_mode)
        if len(self._vote_window) < 3:
            return self._mode
        winner, count = Counter(self._vote_window).most_common(1)[0]
        # Require clear majority (>= 3 of 5 frames)
        if count >= 3:
            return winner
        return self._mode

    def _debounce_mode(self, candidate: GestureMode, now: float) -> GestureMode:
        if candidate == self._mode:
            self._pending_mode = None
            return self._mode

        # Responsive pinch click/release
        if candidate == GestureMode.PINCH and self._mode in (GestureMode.POINTER, GestureMode.NEUTRAL):
            self._enter_mode(GestureMode.PINCH, now)
            return self._mode
        if self._mode == GestureMode.PINCH and candidate != GestureMode.PINCH:
            self._enter_mode(candidate, now)
            return self._mode
        if self._mode == GestureMode.RIGHT_PINCH and candidate != GestureMode.RIGHT_PINCH:
            self._enter_mode(candidate, now)
            return self._mode

        if self._mode == GestureMode.SCROLL:
            debounce_sec = 0.14
        elif candidate == GestureMode.SCROLL:
            debounce_sec = 0.09
        else:
            debounce_sec = 0.06

        if self._pending_mode != candidate:
            self._pending_mode = candidate
            self._pending_since = now
            return self._mode

        if (now - self._pending_since) >= debounce_sec:
            self._enter_mode(candidate, now)
            self._pending_mode = None

        return self._mode

    def _enter_mode(self, new_mode: GestureMode, now: float) -> None:
        old_mode = self._mode

        if old_mode == GestureMode.PINCH:
            if self._left_dragging:
                self.win_input.left_up()
                self._flash("DROP", now)
            else:
                self.win_input.left_click()
                self._flash("LEFT CLICK", now)
            self._left_dragging = False
        elif old_mode == GestureMode.RIGHT_PINCH:
            self._right_click_fired = False
        elif old_mode == GestureMode.SCROLL:
            self._scroll_anchor_y = None
            self._scroll_accum = 0.0
            self.scroll_filter.reset()
        elif old_mode == GestureMode.FIST:
            self._fist_hold_start = None

        self._mode = new_mode
        self.debug_info["mode"] = new_mode.value

        if new_mode == GestureMode.PINCH:
            self.win_input.clear_motion()
            self._left_pinch_start = now
            self._left_dragging = False
            self._cursor_freeze_until = now + (self.config.pinch_freeze_ms / 1000.0)
        elif new_mode == GestureMode.RIGHT_PINCH:
            self.win_input.clear_motion()
            self._right_pinch_start = now
            self._right_click_fired = False
            self._prev_ptr = None
        elif new_mode == GestureMode.SCROLL:
            self.win_input.clear_motion()
            self._prev_ptr = None
            self._scroll_anchor_y = None
            self._scroll_accum = 0.0
            self._last_scroll_ts = now
            self.scroll_filter.reset()
        elif new_mode == GestureMode.POINTER:
            if old_mode != GestureMode.PINCH:
                self._prev_ptr = None
                self.cursor_filter.reset()
        elif new_mode == GestureMode.FIST:
            self._prev_ptr = None
            self._fist_hold_start = now
        else:
            self._prev_ptr = None

    def _flash(self, label: str, now: float, duration: float = 0.35) -> None:
        self._flash_label = label
        self._flash_until = now + duration

    def _move_cursor(self, hand_landmarks, now: float) -> None:
        anchor = hand_landmarks.landmark[5]  # Index knuckle: rock-solid during pinch
        sx, sy = self.cursor_filter.update(anchor.x, anchor.y, now)

        if now < self._cursor_freeze_until:
            self._prev_ptr = (sx, sy, now)
            return

        if self.config.cursor_mode == "absolute":
            m = self.config.absolute_box_margin
            nx = (sx - m) / max(1.0 - 2.0 * m, 0.1)
            ny = (sy - m) / max(1.0 - 2.0 * m, 0.1)
            self.win_input.move_absolute(nx, ny)
        else:
            if self._prev_ptr is not None:
                px_prev, py_prev, pt_prev = self._prev_ptr
                dx = sx - px_prev
                dy = sy - py_prev
                dt = max(now - pt_prev, 0.008)
                px, py = apply_deadzone_and_accel(
                    dx,
                    dy,
                    deadzone=self.config.move_deadzone,
                    sensitivity=self.config.relative_sensitivity,
                    accel_power=self.config.relative_accel_power,
                    dt=dt,
                )
                if px != 0.0 or py != 0.0:
                    self.win_input.move_relative(px, py)
            self._prev_ptr = (sx, sy, now)

    def _handle_scroll(self, hand_landmarks, now: float) -> str:
        lm = hand_landmarks.landmark
        raw_y = 0.5 * (lm[8].y + lm[12].y)
        sy = self.scroll_filter.filter(raw_y, now)

        if self._scroll_anchor_y is None:
            self._scroll_anchor_y = sy
            self._last_scroll_ts = now
            return "SCROLL READY"

        dt = max(min(now - self._last_scroll_ts, 0.1), 1e-3)
        self._last_scroll_ts = now

        offset = sy - self._scroll_anchor_y
        deadzone = 0.028

        if abs(offset) <= deadzone:
            self._scroll_accum = 0.0
            return "SCROLL HOLD"

        eff = abs(offset) - deadzone
        direction = -1.0 if offset > 0 else 1.0
        speed_per_sec = min(2400.0, 240.0 + (eff ** 1.15) * 9500.0)
        self._scroll_accum += direction * speed_per_sec * dt

        tick = 30
        if abs(self._scroll_accum) >= tick:
            n_ticks = int(self._scroll_accum / tick)
            delta = n_ticks * tick
            self.win_input.scroll(delta)
            self._scroll_accum -= delta

        return "SCROLL UP" if direction > 0 else "SCROLL DOWN"

    def process_active(self, hand_landmarks, now: float) -> GestureResult:
        palm_spd = self._palm_speed(hand_landmarks, now)
        raw_mode = self._classify_raw_mode(hand_landmarks, palm_spd)
        voted = self._voted_mode(raw_mode)
        mode = self._debounce_mode(voted, now)

        if mode == GestureMode.FIST:
            if self._fist_hold_start is None:
                self._fist_hold_start = now
            held = now - self._fist_hold_start
            if held >= self.config.pause_hold_sec:
                self._fist_hold_start = None
                self.reset_tracking()
                return GestureResult(label="PAUSING", pause_triggered=True)
            pct = int((held / max(self.config.pause_hold_sec, 0.1)) * 100)
            return GestureResult(label=f"FIST ({pct}%)")

        if mode == GestureMode.SCROLL:
            return GestureResult(label=self._handle_scroll(hand_landmarks, now))

        if mode == GestureMode.PINCH:
            if not self._left_dragging and (now - self._left_pinch_start) >= self.config.drag_hold_sec:
                self._left_dragging = True
                self.win_input.left_down()
            if self._left_dragging:
                self._move_cursor(hand_landmarks, now)
                return GestureResult(label="DRAGGING")
            return GestureResult(label="PINCH")

        if mode == GestureMode.RIGHT_PINCH:
            if (
                not self._right_click_fired
                and (now - self._right_pinch_start) >= self.config.right_click_hold_sec
                and (now - self._last_right_click_ts) >= self.config.right_click_cooldown_sec
            ):
                self.win_input.right_click()
                self._right_click_fired = True
                self._last_right_click_ts = now
                self._flash("RIGHT CLICK", now)
                return GestureResult(label="RIGHT CLICK")
            return GestureResult(label="3-FINGER (R-CLICK)")

        if mode == GestureMode.POINTER:
            self._move_cursor(hand_landmarks, now)
            if now < self._flash_until and self._flash_label:
                return GestureResult(label=self._flash_label)
            return GestureResult(label="POINTER")

        if now < self._flash_until and self._flash_label:
            return GestureResult(label=self._flash_label)
        return GestureResult(label="NEUTRAL")
