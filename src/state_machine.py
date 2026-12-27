"""2-layer state machine: OFF -> LOCKED -> SLEEPING -> ACTIVE / PAUSED."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .config import Config
from .gestures import GestureEngine
from .media_slides import MediaSlidesController
from .owner_auth import OwnerAuthenticator
from .win_input import HardwareActivityMonitor


class AirState(str, Enum):
    OFF = "OFF"
    LOCKED = "LOCKED"
    SLEEPING = "SLEEPING"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"


@dataclass
class StateSnapshot:
    state: AirState
    gesture_label: str
    owner_verified: bool
    mode: str
    cursor_mode: str


class AirStateMachine:
    """Coordinates owner lock, hardware coexistence, and active gesture tracking."""

    def __init__(
        self,
        config: Config,
        auth: OwnerAuthenticator,
        gestures: GestureEngine,
        hw_monitor: HardwareActivityMonitor,
        media_ctrl: MediaSlidesController | None = None,
    ) -> None:
        self.config = config
        self.auth = auth
        self.gestures = gestures
        self.hw_monitor = hw_monitor
        self.media_ctrl = media_ctrl

        self.state: AirState = AirState.LOCKED if config.owner_lock_enabled else AirState.SLEEPING
        self.gesture_label: str = "WAITING"
        self.owner_verified: bool = not config.owner_lock_enabled
        self._last_hand_seen_ts: float = 0.0

    def set_off(self) -> None:
        self.state = AirState.OFF
        self.gesture_label = "CAMERA OFF"
        self.gestures.reset_tracking()
        self.gestures.reset_hold_timers()
        self.auth.reset_session()

    def set_on(self) -> None:
        self.gestures.reset_tracking()
        self.gestures.reset_hold_timers()
        self.auth.reset_session()
        if self.config.owner_lock_enabled:
            self.state = AirState.LOCKED
            self.gesture_label = "VERIFYING OWNER"
            self.owner_verified = False
        else:
            self.state = AirState.SLEEPING
            self.gesture_label = "PALM TO WAKE"
            self.owner_verified = True

    def manual_pause(self) -> None:
        if self.state == AirState.ACTIVE:
            self.gestures.reset_tracking()
            self.state = AirState.PAUSED
            self.gesture_label = "PAUSED"

    def step(self, frame_bgr, face_results, hand_results, now: float) -> StateSnapshot:
        if self.state == AirState.OFF:
            return self.snapshot()

        multi_faces = face_results.multi_face_landmarks if face_results else None
        force_verify = self.state == AirState.LOCKED
        if face_results is not None or force_verify:
            verified = self.auth.update(frame_bgr, multi_faces, now, force_verify=force_verify)
            self.owner_verified = verified
        else:
            verified = self.owner_verified

        if not verified:
            self.gestures.reset_tracking()
            self.gestures.reset_hold_timers()
            self.state = AirState.LOCKED
            if not self.auth.is_enrolled:
                self.gesture_label = "NOT ENROLLED"
            elif self.auth.owner_box is not None and not self.auth.liveness_passed:
                self.gesture_label = "BLINK TO UNLOCK"
            else:
                self.gesture_label = "OWNER LOCKED"
            return self.snapshot()

        if self.state == AirState.LOCKED:
            self.state = AirState.SLEEPING
            self.gesture_label = "PALM TO WAKE"

        if self.config.mode == "coexist":
            since_hw = self.hw_monitor.seconds_since_hardware_input(now)
            if since_hw < self.config.hardware_override_sleep_sec:
                if self.state == AirState.ACTIVE:
                    self.gestures.reset_tracking()
                self.state = AirState.SLEEPING
                self.gesture_label = "MOUSE/KB PRIORITY"
                return self.snapshot()

        multi_hands = hand_results.multi_hand_landmarks if hand_results else None
        owner_hand = self.auth.select_owner_hand(multi_hands)

        if owner_hand is None:
            self.gestures.reset_hold_timers()
            if self.state == AirState.ACTIVE:
                if (now - self._last_hand_seen_ts) >= self.config.idle_pause_sec:
                    self.gestures.reset_tracking()
                    self.state = AirState.PAUSED
                    self.gesture_label = "HAND ABSENT"
                else:
                    self.gesture_label = "NO HAND"
            else:
                self.gesture_label = "PALM TO WAKE"
            return self.snapshot()

        self._last_hand_seen_ts = now

        if self.state in (AirState.SLEEPING, AirState.PAUSED):
            woke, progress = self.gestures.check_wake_pose(owner_hand, now)
            if woke:
                self.gestures.reset_tracking()
                self.state = AirState.ACTIVE
                self.gesture_label = "ACTIVE"
            elif progress > 0.0:
                self.gesture_label = f"WAKING {int(progress * 100)}%"
            else:
                self.gesture_label = "PALM TO WAKE"
            return self.snapshot()

        if self.state == AirState.ACTIVE:
            if self.config.control_profile == "media_slides" and self.media_ctrl is not None:
                res = self.media_ctrl.process(owner_hand, now)
            else:
                res = self.gestures.process_active(owner_hand, now)
            if res.pause_triggered:
                self.state = AirState.PAUSED
                self.gesture_label = "PAUSED"
            else:
                self.gesture_label = res.label
            return self.snapshot()

        return self.snapshot()

    def snapshot(self) -> StateSnapshot:
        return StateSnapshot(
            state=self.state,
            gesture_label=self.gesture_label,
            owner_verified=self.owner_verified,
            mode=self.config.mode,
            cursor_mode=self.config.cursor_mode,
        )
