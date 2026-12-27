"""Background camera + MediaPipe daemon loop for AirControl."""

from __future__ import annotations

import math
import subprocess
import sys
import threading
import time
from typing import Optional

import cv2
import mediapipe as mp

from .config import Config, ROOT_DIR
from .gestures import GestureEngine
from .hud import StatusHUD
from .ironman_audio import play_power_down_fx, play_suit_up_fx
from .ironman_mask import draw_ironman_face_mask
from .media_slides import MediaSlidesController
from .owner_auth import OwnerAuthenticator, run_enrollment
from .state_machine import AirState, AirStateMachine
from .tray import AirTrayController
from .win_input import HardwareActivityMonitor, WindowsInput


class AirControlDaemon:
    """Orchestrates webcam capture, MediaPipe inference, owner auth, gestures, HUD, and tray."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.win_input = WindowsInput()
        self.hw_monitor = HardwareActivityMonitor()
        self.auth = OwnerAuthenticator(config)
        self.gestures = GestureEngine(config, self.win_input)
        self.media_ctrl = MediaSlidesController(config, self.win_input, self.gestures)
        self.sm = AirStateMachine(config, self.auth, self.gestures, self.hw_monitor, media_ctrl=self.media_ctrl)
        self.hud = StatusHUD(visible=config.show_hud)

        self._stop_event = threading.Event()
        self._camera_enabled = threading.Event()
        self._camera_enabled.set()
        self._enroll_requested = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None

        # Iron Man Mark 85 Suit-Up state (triggered by Two Boxing Fists)
        self._suit_active: bool = False
        self._suit_start_ts: float = 0.0
        self._suit_hud_launched: bool = False
        self._suit_hud_proc: Optional[subprocess.Popen] = None
        self._two_fist_start: Optional[float] = None
        self._last_suit_toggle_ts: float = 0.0

        self.tray = AirTrayController(
            config=config,
            on_toggle_camera=self.toggle_camera,
            on_set_mode=self.set_mode,
            on_set_cursor_mode=self.set_cursor_mode,
            on_set_control_profile=self.set_control_profile,
            on_toggle_hud=self.toggle_hud,
            on_toggle_preview=self.toggle_preview,
            on_re_enroll=self.request_re_enroll,
            on_quit=self.stop,
        )

    def toggle_camera(self) -> None:
        if self._camera_enabled.is_set():
            self._camera_enabled.clear()
            self._disengage_suit(silent=True)
            self.sm.set_off()
            snap = self.sm.snapshot()
            self.hud.update(snap)
            self.tray.update_state(snap.state)
            print("[AirControl] Camera OFF (privacy mode)")
        else:
            self._camera_enabled.set()
            self.sm.set_on()
            snap = self.sm.snapshot()
            self.hud.update(snap)
            self.tray.update_state(snap.state)
            print("[AirControl] Camera ON")

    def set_mode(self, mode: str) -> None:
        self.config.mode = mode
        self.config.save()
        print(f"[AirControl] Mode -> {mode}")

    def set_cursor_mode(self, cursor_mode: str) -> None:
        self.config.cursor_mode = cursor_mode
        self.gestures.reset_tracking()
        self.config.save()
        print(f"[AirControl] Cursor mode -> {cursor_mode}")

    def set_control_profile(self, profile: str) -> None:
        self.config.control_profile = profile
        self.gestures.reset_tracking()
        self.media_ctrl.reset()
        self.config.save()
        print(f"[AirControl] Control profile -> {profile}")

    def toggle_hud(self) -> None:
        self.config.show_hud = not self.config.show_hud
        self.hud.set_visible(self.config.show_hud)
        self.config.save()

    def toggle_preview(self) -> None:
        self.config.show_debug_preview = not self.config.show_debug_preview
        self.config.save()

    def request_re_enroll(self) -> None:
        self._enroll_requested.set()

    def start(self) -> None:
        self.hw_monitor.start()
        self.hud.start()
        self._stop_event.clear()
        self._worker_thread = threading.Thread(target=self._loop, daemon=True)
        self._worker_thread.start()
        # System tray runs on main thread until Quit
        self.tray.run()

    def stop(self) -> None:
        self._stop_event.set()
        self._disengage_suit(silent=True)
        self.win_input.release_all()
        self.hw_monitor.stop()
        self.hud.stop()

    @staticmethod
    def _is_closed_fist(hand_landmarks) -> bool:
        """Check if a hand is a closed boxing fist (all 4 fingers curled)."""
        lm = hand_landmarks.landmark
        wrist = lm[0]
        for tip_i, pip_i in ((8, 6), (12, 10), (16, 14), (20, 18)):
            d_tip = math.hypot(lm[tip_i].x - wrist.x, lm[tip_i].y - wrist.y)
            d_pip = math.hypot(lm[pip_i].x - wrist.x, lm[pip_i].y - wrist.y)
            if d_tip > d_pip * 1.06:
                return False
        return True

    def _engage_suit(self, now: float) -> None:
        self._suit_active = True
        self._suit_start_ts = now
        self._suit_hud_launched = False
        play_suit_up_fx(with_voice=True)
        print("[AirControl] J.A.R.V.I.S. // MARK 85 7-STAGE SUIT-UP INITIATED!")

    def _launch_jarvis_hud(self) -> None:
        if self._suit_hud_launched:
            return
        self._suit_hud_launched = True
        try:
            self._suit_hud_proc = subprocess.Popen(
                [sys.executable, "-m", "src.ironman_hud"],
                cwd=str(ROOT_DIR),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            print(f"[AirControl] Could not launch JARVIS HUD: {exc}")

    def _disengage_suit(self, silent: bool = False) -> None:
        if self._suit_active and not silent:
            play_power_down_fx()
            print("[AirControl] J.A.R.V.I.S. // MARK 85 DISENGAGED")
        self._suit_active = False
        self._suit_hud_launched = False
        if self._suit_hud_proc is not None:
            try:
                self._suit_hud_proc.terminate()
            except Exception:
                pass
            self._suit_hud_proc = None

    def _check_two_boxing_fists(self, hand_results, now: float) -> bool:
        """Detect Two Boxing Fists held for 0.50s to toggle Iron Man Suit-Up."""
        hands_list = hand_results.multi_hand_landmarks if hand_results else None
        if (
            hands_list
            and len(hands_list) >= 2
            and self._is_closed_fist(hands_list[0])
            and self._is_closed_fist(hands_list[1])
            and (now - self._last_suit_toggle_ts) > 2.5
        ):
            if self._two_fist_start is None:
                self._two_fist_start = now
            elif (now - self._two_fist_start) >= 0.50:
                self._two_fist_start = None
                self._last_suit_toggle_ts = now
                if self._suit_active:
                    self._disengage_suit()
                else:
                    self._engage_suit(now)
                return True
            return True
        self._two_fist_start = None
        return False

    def _open_camera(self) -> Optional[cv2.VideoCapture]:
        for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY):
            cap = cv2.VideoCapture(self.config.camera_index, backend)
            if not cap.isOpened():
                cap.release()
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.camera_width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.camera_height)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            valid = False
            for _ in range(8):
                ok, test_frame = cap.read()
                if ok and test_frame is not None and float(test_frame.mean()) > 2.0:
                    valid = True
                    break
                time.sleep(0.03)
            if valid:
                return cap
            cap.release()
        return None

    def _draw_debug(self, frame, snap, hand_results, face_results=None, now: float = 0.0) -> None:
        h, w = frame.shape[:2]

        # Draw live 7-stage mechanical Iron Man Mark 85 helmet assembly on face when Suited Up!
        if self._suit_active and face_results and face_results.multi_face_landmarks:
            elapsed_suit = max(0.0, now - self._suit_start_ts)
            draw_ironman_face_mask(frame, face_results.multi_face_landmarks[0], elapsed_sec=elapsed_suit)

        if self.auth.owner_box is not None and not self._suit_active:
            b = self.auth.owner_box
            color = (0, 220, 120) if snap.owner_verified else (0, 180, 255)
            cv2.rectangle(frame, (int(b.x1 * w), int(b.y1 * h)), (int(b.x2 * w), int(b.y2 * h)), color, 2)
            cv2.putText(
                frame,
                f"OWNER ({b.similarity:.2f})",
                (int(b.x1 * w), max(20, int(b.y1 * h) - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
            )

        if hand_results and hand_results.multi_hand_landmarks:
            for hand in hand_results.multi_hand_landmarks:
                mp.solutions.drawing_utils.draw_landmarks(
                    frame, hand, mp.solutions.hands.HAND_CONNECTIONS
                )

        cv2.putText(
            frame,
            f"{snap.state.value} | {snap.gesture_label} | {snap.mode}",
            (12, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2,
        )
        # Live finger-state & pinch telemetry bar (T I M R P)
        dbg = self.gestures.debug_info
        fingers = dbg.get("fingers", [False] * 5)
        names = ("T", "I", "M", "R", "P")
        for idx, (name, is_up) in enumerate(zip(names, fingers)):
            bx = 12 + idx * 34
            by = 44
            col = (40, 220, 120) if is_up else (70, 70, 80)
            cv2.rectangle(frame, (bx, by), (bx + 28, by + 24), col, -1)
            cv2.putText(frame, name, (bx + 8, by + 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (15, 15, 20), 2)
        cv2.putText(
            frame,
            f"Pinch L:{dbg.get('left_r', 0):.2f}  R:{dbg.get('right_r', 0):.2f}",
            (190, 62),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (220, 230, 240),
            1,
        )
        cv2.imshow("AirControl — Debug Preview", frame)
        cv2.waitKey(1)

    def _loop(self) -> None:
        face_mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=2,
            refine_landmarks=False,
            min_detection_confidence=0.55,
            min_tracking_confidence=0.55,
        )
        hands = mp.solutions.hands.Hands(
            max_num_hands=2,
            model_complexity=1,
            min_detection_confidence=0.65,
            min_tracking_confidence=0.60,
        )

        cap: Optional[cv2.VideoCapture] = None
        preview_open = False
        last_face_check_ts = 0.0
        last_snap = None

        try:
            while not self._stop_event.is_set():
                # Handle re-enrollment request cleanly by releasing camera first
                if self._enroll_requested.is_set():
                    self._enroll_requested.clear()
                    if cap is not None:
                        cap.release()
                        cap = None
                    if preview_open:
                        cv2.destroyAllWindows()
                        preview_open = False
                    run_enrollment(self.config)
                    self.auth.load_profile()
                    self.sm.set_on()
                    continue

                if not self._camera_enabled.is_set():
                    if cap is not None:
                        cap.release()
                        cap = None
                    if preview_open:
                        cv2.destroyAllWindows()
                        preview_open = False
                    time.sleep(0.15)
                    continue

                if cap is None:
                    cap = self._open_camera()
                    if cap is None:
                        print("[AirControl] Waiting for webcam...")
                        time.sleep(1.0)
                        continue

                t0 = time.monotonic()
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue

                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                rgb.flags.writeable = False

                now = time.monotonic()
                # Performance key: only run FaceMesh when LOCKED, every owner_verify_interval_sec,
                # OR smoothly on preview frames while Iron Man 3D Face Mask is active!
                need_face = (
                    (self._suit_active and self.config.show_debug_preview)
                    or (
                        self.config.owner_lock_enabled
                        and (
                            self.sm.state == AirState.LOCKED
                            or (now - last_face_check_ts) >= self.config.owner_verify_interval_sec
                        )
                    )
                )
                if need_face:
                    face_res = face_mesh.process(rgb)
                    last_face_check_ts = now
                else:
                    face_res = None

                hand_res = hands.process(rgb)

                # Check Two Boxing Fists for Iron Man / JARVIS Suit-Up
                boxing_held = self._check_two_boxing_fists(hand_res, now)
                # Boot fullscreen JARVIS HUD right when Stage 6 faceplate slams shut (4.25s)
                if self._suit_active and not self._suit_hud_launched and (now - self._suit_start_ts) >= 4.25:
                    self._launch_jarvis_hud()

                snap = self.sm.step(frame, face_res, hand_res, now)
                if boxing_held:
                    snap.gesture_label = "SUITING UP..." if not self._suit_active else "DISENGAGING SUIT..."
                if snap != last_snap:
                    self.hud.update(snap)
                    self.tray.update_state(snap.state)
                    last_snap = snap

                if self.config.show_debug_preview:
                    self._draw_debug(frame, snap, hand_res, face_res, now)
                    preview_open = True
                elif preview_open:
                    cv2.destroyAllWindows()
                    preview_open = False

                # Adaptive FPS: 30 FPS when ACTIVE, 5 FPS when SLEEPING/LOCKED/PAUSED
                target_fps = (
                    self.config.active_fps
                    if snap.state == AirState.ACTIVE
                    else self.config.sleeping_fps
                )
                elapsed = time.monotonic() - t0
                sleep_for = max(0.0, (1.0 / max(target_fps, 1)) - elapsed)
                if sleep_for > 0:
                    time.sleep(sleep_for)
        finally:
            if cap is not None:
                cap.release()
            cv2.destroyAllWindows()
            face_mesh.close()
            hands.close()
            self.win_input.release_all()
