"""Lean-back Media & Presentation gesture controller (YouTube, Spotify, VLC, PowerPoint, Slides).

Clean, zero-cursor-hijack gesture set:
  - Swipe Right / Left  -> Next/Prev Slide (PowerPoint/Slides), +10s/-10s (YouTube), Next/Prev Track (Spotify/VLC)
  - Open Palm (0.45s)   -> Play / Pause
  - Two Fingers Up/Down -> Smooth Volume Up / Volume Down
  - Three Fingers (0.35s) -> Fullscreen (YouTube/VLC) or Mute (General/Spotify)
  - Closed Fist (0.60s) -> Pause tracking safely
"""

from __future__ import annotations

import ctypes
import math
from collections import deque
from ctypes import wintypes
from typing import Deque, Optional, Tuple

from .config import Config
from .gestures import GestureEngine, GestureResult
from .win_input import WindowsInput

# Windows Virtual Keys
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32
_user32.GetForegroundWindow.restype = wintypes.HWND
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL


def detect_media_context() -> str:
    """Return 'YOUTUBE', 'SLIDES', or 'MEDIA' based on the active Windows foreground app."""
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return "MEDIA"
        length = _user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.lower()

        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = ""
        if pid.value:
            hproc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if hproc:
                try:
                    size = wintypes.DWORD(260)
                    pbuf = ctypes.create_unicode_buffer(260)
                    if _kernel32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(size)):
                        proc = pbuf.value.rsplit("\\", 1)[-1].lower()
                finally:
                    _kernel32.CloseHandle(hproc)

        if "youtube" in title:
            return "YOUTUBE"
        if "powerpnt" in proc or any(k in title for k in ("powerpoint", "google slides", "canva", "presentation")):
            return "SLIDES"
        return "MEDIA"
    except Exception:
        return "MEDIA"


class MediaSlidesController:
    """Dedicated lean-back remote controller for Media & Presentations."""

    def __init__(self, config: Config, win_input: WindowsInput, gestures: GestureEngine) -> None:
        self.config = config
        self.win_input = win_input
        self.gestures = gestures

        # Swipe trajectory history: (x, y, t)
        self._swipe_hist: Deque[Tuple[float, float, float]] = deque(maxlen=14)
        self._last_swipe_ts: float = 0.0

        # Hold timers & cooldowns
        self._palm_start: Optional[float] = None
        self._last_playpause_ts: float = 0.0
        self._three_start: Optional[float] = None
        self._last_three_ts: float = 0.0
        self._fist_start: Optional[float] = None

        # Two-finger smooth volume state
        self._vol_anchor_y: Optional[float] = None
        self._last_vol_step_ts: float = 0.0

        # HUD feedback flash
        self._flash_label: str = ""
        self._flash_until: float = 0.0

    def reset(self) -> None:
        self._swipe_hist.clear()
        self._palm_start = None
        self._three_start = None
        self._fist_start = None
        self._vol_anchor_y = None

    def _flash(self, label: str, now: float, dur: float = 0.65) -> GestureResult:
        self._flash_label = label
        self._flash_until = now + dur
        return GestureResult(label=label)

    def _fire_swipe(self, direction: str, now: float) -> GestureResult:
        ctx = detect_media_context()
        self._last_swipe_ts = now
        self._swipe_hist.clear()
        self._palm_start = None

        if ctx == "SLIDES":
            if direction == "RIGHT":
                self.win_input.send_key_combo([VK_RIGHT])
                return self._flash("NEXT SLIDE ->", now)
            self.win_input.send_key_combo([VK_LEFT])
            return self._flash("<- PREV SLIDE", now)

        if ctx == "YOUTUBE":
            if direction == "RIGHT":
                self.win_input.send_key_combo([ord("L")])
                return self._flash("YOUTUBE +10s", now)
            self.win_input.send_key_combo([ord("J")])
            return self._flash("YOUTUBE -10s", now)

        if direction == "RIGHT":
            self.win_input.send_key_combo([VK_MEDIA_NEXT_TRACK])
            return self._flash("NEXT TRACK >>", now)
        self.win_input.send_key_combo([VK_MEDIA_PREV_TRACK])
        return self._flash("<< PREV TRACK", now)

    def process(self, hand_landmarks, now: float) -> GestureResult:
        thumb, index, middle, ring, pinky = self.gestures._update_finger_states(hand_landmarks)
        lm = hand_landmarks.landmark
        palm = lm[9]

        # 1. Closed Fist (0.6s) -> Pause safely
        is_fist = (not index) and (not middle) and (not ring) and (not pinky)
        if is_fist:
            self._swipe_hist.clear()
            self._vol_anchor_y = None
            self._palm_start = None
            self._three_start = None
            if self._fist_start is None:
                self._fist_start = now
            held = now - self._fist_start
            if held >= self.config.pause_hold_sec:
                self._fist_start = None
                self.reset()
                return GestureResult(label="PAUSING", pause_triggered=True)
            pct = int((held / max(self.config.pause_hold_sec, 0.1)) * 100)
            return GestureResult(label=f"FIST ({pct}%)")
        self._fist_start = None

        # 2. Two Fingers Up (Index + Middle) -> Smooth Volume Up / Down
        if index and middle and (not ring) and (not pinky):
            self._swipe_hist.clear()
            self._palm_start = None
            self._three_start = None
            cur_y = 0.5 * (lm[8].y + lm[12].y)
            if self._vol_anchor_y is None:
                self._vol_anchor_y = cur_y
                return GestureResult(label="VOLUME READY")
            offset = cur_y - self._vol_anchor_y
            if abs(offset) > 0.032 and (now - self._last_vol_step_ts) >= 0.14:
                self._last_vol_step_ts = now
                if offset < 0:
                    self.win_input.send_key_combo([VK_VOLUME_UP])
                    return GestureResult(label="VOLUME +")
                self.win_input.send_key_combo([VK_VOLUME_DOWN])
                return GestureResult(label="VOLUME -")
            return GestureResult(label="VOLUME HOLD")
        self._vol_anchor_y = None

        # 3. Three Fingers Up (0.35s) -> Fullscreen (YouTube) / Mute (Media)
        if index and middle and ring and (not pinky):
            self._swipe_hist.clear()
            self._palm_start = None
            if self._three_start is None:
                self._three_start = now
            if (now - self._three_start) >= 0.35 and (now - self._last_three_ts) >= 1.1:
                self._last_three_ts = now
                self._three_start = None
                ctx = detect_media_context()
                if ctx == "YOUTUBE":
                    self.win_input.send_key_combo([ord("F")])
                    return self._flash("FULLSCREEN", now)
                self.win_input.send_key_combo([VK_VOLUME_MUTE])
                return self._flash("MUTE TOGGLE", now)
            return GestureResult(label="3-FINGER ACTION")
        self._three_start = None

        # 4. Open Hand (4-5 fingers) -> Quick Horizontal Swipe OR Steady Hold Play/Pause
        if index and middle and ring and pinky:
            self._swipe_hist.append((palm.x, palm.y, now))
            # Check fast horizontal swipe over last ~0.30s
            if (now - self._last_swipe_ts) >= 0.70 and len(self._swipe_hist) >= 4:
                x0, y0, t0 = self._swipe_hist[0]
                dt = now - t0
                dx = palm.x - x0
                dy = palm.y - y0
                if 0.06 <= dt <= 0.42 and abs(dx) >= 0.17 and abs(dx) > abs(dy) * 1.8:
                    return self._fire_swipe("RIGHT" if dx > 0 else "LEFT", now)

            # Check steady Open Palm hold for Play / Pause (no large movement)
            if len(self._swipe_hist) >= 2:
                xs = [p[0] for p in self._swipe_hist]
                still = (max(xs) - min(xs)) < 0.045
            else:
                still = True

            if still and (now - self._last_playpause_ts) >= 1.2 and (now - self._last_swipe_ts) >= 0.75:
                if self._palm_start is None:
                    self._palm_start = now
                elif (now - self._palm_start) >= 0.48:
                    self._palm_start = None
                    self._last_playpause_ts = now
                    ctx = detect_media_context()
                    if ctx == "YOUTUBE":
                        self.win_input.send_key_combo([ord("K")])
                    else:
                        self.win_input.send_key_combo([VK_MEDIA_PLAY_PAUSE])
                    return self._flash("PLAY / PAUSE", now)
            else:
                self._palm_start = None

            if now < self._flash_until and self._flash_label:
                return GestureResult(label=self._flash_label)
            return GestureResult(label="MEDIA REMOTE READY")

        self._swipe_hist.clear()
        self._palm_start = None
        if now < self._flash_until and self._flash_label:
            return GestureResult(label=self._flash_label)
        return GestureResult(label="MEDIA / SLIDES")
