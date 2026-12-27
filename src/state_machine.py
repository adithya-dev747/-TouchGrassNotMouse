"""2-layer state machine: OFF -> LOCKED -> SLEEPING -> ACTIVE / PAUSED."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .config import Config
from .gestures import GestureEngine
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
    ) -> None:
        self.config = config
        self.auth = auth
        self.gestures = gestures
        self.hw_monitor = hw_monitor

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

            # Path B: Secret 2-step finger unlock PIN (works even if lighting changed today)
            multi_hands = hand_results.multi_hand_landmarks if hand_results else None
            pin_hand = multi_hands[0] if multi_hands else None
            pin_ok, pin_hint = self.gestures.check_unlock_pin(pin_hand, now)
            if pin_ok:
                self.auth.authorize_by_pin(multi_faces, now)
                self.owner_verified = True
                self._last_hand_seen_ts = now
                self.gestures.reset_tracking()
                self.state = AirState.ACTIVE
                self.gesture_label = "PIN UNLOCKED"
                return self.snapshot()

            if pin_hint:
                self.gesture_label = pin_hint
            elif not self.auth.is_enrolled:
                self.gesture_label = "NOT ENROLLED / PIN"
            elif self.auth.owner_box is not None and not self.auth.liveness_passed:
                self.gesture_label = "BLINK OR PIN"
            else:
                seq = " -> ".join(self.config.unlock_pin_sequence)
                self.gesture_label = f"LOCKED ({seq})"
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
        owner_hands = self.auth.select_owner_hands(multi_hands)
        owner_hand = owner_hands[0] if owner_hands else None

        if owner_hand is None:
            self.gestures.reset_hold_timers()
            self.gestures.reset_zoom()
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
            self.gestures.reset_zoom()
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
            # Check Two-Hand Pinch-to-Zoom first when both owner hands are visible
            if len(owner_hands) == 2:
                zoom_res = self.gestures.process_two_hand_zoom(owner_hands[0], owner_hands[1], now)
                if zoom_res is not None:
                    self.gesture_label = zoom_res.label
                    return self.snapshot()
            else:
                self.gestures.reset_zoom()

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
