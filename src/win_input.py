"""Native Windows SendInput cursor/scroll injection and physical hardware activity monitor."""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from typing import Optional

from pynput import keyboard, mouse

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_MOVE = 0x0001

_EXTENDED_VKS = {
    0x25, 0x26, 0x27, 0x28,  # Arrow keys
    0x5B, 0x5C,              # Left/Right Win
    0xAD, 0xAE, 0xAF,        # Volume Mute/Down/Up
    0xB0, 0xB1, 0xB2, 0xB3,  # Media Next/Prev/Stop/PlayPause
}
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000

LLMHF_INJECTED = 0x00000001
LLKHF_INJECTED = 0x00000010

ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("u", _INPUT_UNION),
    ]


_user32 = ctypes.windll.user32


def _send_key(vk: int, key_up: bool = False) -> None:
    scan = _user32.MapVirtualKeyW(int(vk), 0)
    flags = 0
    if int(vk) in _EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    if key_up:
        flags |= KEYEVENTF_KEYUP
    inp = INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(
            wVk=int(vk),
            wScan=int(scan),
            dwFlags=flags,
            time=0,
            dwExtraInfo=0x41495243,
        ),
    )
    _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def get_cursor_pos() -> tuple[int, int]:
    pt = _POINT()
    if _user32.GetCursorPos(ctypes.byref(pt)):
        return int(pt.x), int(pt.y)
    return 960, 540


def _send_mouse(flags: int, dx: int = 0, dy: int = 0, mouse_data: int = 0) -> None:
    inp = INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(
            dx=int(dx),
            dy=int(dy),
            mouseData=int(mouse_data) & 0xFFFFFFFF,
            dwFlags=int(flags),
            time=0,
            dwExtraInfo=0x41495243,
        ),
    )
    _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


class WindowsInput:
    """Zero-dependency native Windows mouse/scroll controller with 120Hz smooth interpolation."""

    def __init__(self) -> None:
        self._left_held = False
        self._lock = threading.Lock()
        self._pending_x: float = 0.0
        self._pending_y: float = 0.0
        self._rem_x: float = 0.0
        self._rem_y: float = 0.0
        self._stop_interp = threading.Event()
        self._interp_thread = threading.Thread(target=self._interp_loop, daemon=True)
        self._interp_thread.start()

    def _interp_loop(self) -> None:
        """Distributes camera-frame cursor deltas smoothly at ~120 Hz with sub-pixel precision."""
        while not self._stop_interp.is_set():
            ix = 0
            iy = 0
            with self._lock:
                if abs(self._pending_x) > 0.01 or abs(self._pending_y) > 0.01:
                    # Emit 35% of remaining delta every ~8ms -> silky exponential glide with ~0 lag
                    step_x = self._pending_x * 0.38
                    step_y = self._pending_y * 0.38
                    if abs(self._pending_x) < 0.8:
                        step_x = self._pending_x
                    if abs(self._pending_y) < 0.8:
                        step_y = self._pending_y
                    self._pending_x -= step_x
                    self._pending_y -= step_y

                    self._rem_x += step_x
                    self._rem_y += step_y
                    ix = int(self._rem_x)
                    iy = int(self._rem_y)
                    self._rem_x -= ix
                    self._rem_y -= iy

            if ix != 0 or iy != 0:
                _send_mouse(MOUSEEVENTF_MOVE, dx=ix, dy=iy)
            time.sleep(0.008)

    def clear_motion(self) -> None:
        """Instantly stop any in-flight interpolated cursor motion (e.g., on pinch/pause)."""
        with self._lock:
            self._pending_x = 0.0
            self._pending_y = 0.0
            self._rem_x = 0.0
            self._rem_y = 0.0

    def move_relative(self, dx: float, dy: float) -> None:
        if dx == 0.0 and dy == 0.0:
            return
        with self._lock:
            self._pending_x += dx
            self._pending_y += dy

    def move_absolute(self, norm_x: float, norm_y: float) -> None:
        self.clear_motion()
        nx = max(0.0, min(1.0, norm_x))
        ny = max(0.0, min(1.0, norm_y))
        abs_x = int(nx * 65535)
        abs_y = int(ny * 65535)
        _send_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, dx=abs_x, dy=abs_y)

    def left_click(self) -> None:
        self.clear_motion()
        _send_mouse(MOUSEEVENTF_LEFTDOWN)
        _send_mouse(MOUSEEVENTF_LEFTUP)

    def left_down(self) -> None:
        if not self._left_held:
            self.clear_motion()
            _send_mouse(MOUSEEVENTF_LEFTDOWN)
            self._left_held = True

    def left_up(self) -> None:
        if self._left_held:
            _send_mouse(MOUSEEVENTF_LEFTUP)
            self._left_held = False

    def release_all(self) -> None:
        self.clear_motion()
        if self._left_held:
            _send_mouse(MOUSEEVENTF_LEFTUP)
            self._left_held = False

    def right_click(self) -> None:
        _send_mouse(MOUSEEVENTF_RIGHTDOWN)
        _send_mouse(MOUSEEVENTF_RIGHTUP)

    def scroll(self, wheel_delta: int) -> None:
        if wheel_delta == 0:
            return
        _send_mouse(MOUSEEVENTF_WHEEL, mouse_data=wheel_delta)

    def ctrl_scroll(self, wheel_delta: int) -> None:
        """Universal Windows smooth zoom (Ctrl + Mouse Wheel)."""
        if wheel_delta == 0:
            return
        _send_key(0x11, key_up=False)  # VK_CONTROL down
        _send_mouse(MOUSEEVENTF_WHEEL, mouse_data=wheel_delta)
        _send_key(0x11, key_up=True)   # VK_CONTROL up

    def send_key_combo(self, vk_codes: list[int], repeat: int = 1) -> None:
        """Press and release a Windows virtual-key chord (e.g., [VK_CONTROL, ord('C')])."""
        for _ in range(max(1, repeat)):
            for vk in vk_codes:
                _send_key(vk, key_up=False)
            time.sleep(0.035)
            for vk in reversed(vk_codes):
                _send_key(vk, key_up=True)
            if repeat > 1:
                time.sleep(0.025)


class HardwareActivityMonitor:
    """Detects physical (non-injected) mouse, trackpad, and keyboard usage."""

    def __init__(self) -> None:
        self.last_hardware_ts: float = 0.0
        self._mouse_listener: Optional[mouse.Listener] = None
        self._key_listener: Optional[keyboard.Listener] = None

    def _mouse_filter(self, msg, data) -> bool:
        if not (getattr(data, "flags", 0) & LLMHF_INJECTED):
            self.last_hardware_ts = time.monotonic()
        return True

    def _key_filter(self, msg, data) -> bool:
        if not (getattr(data, "flags", 0) & LLKHF_INJECTED):
            self.last_hardware_ts = time.monotonic()
        return True

    def start(self) -> None:
        self._mouse_listener = mouse.Listener(win32_event_filter=self._mouse_filter)
        self._key_listener = keyboard.Listener(win32_event_filter=self._key_filter)
        self._mouse_listener.daemon = True
        self._key_listener.daemon = True
        self._mouse_listener.start()
        self._key_listener.start()

    def stop(self) -> None:
        if self._mouse_listener:
            self._mouse_listener.stop()
            self._mouse_listener = None
        if self._key_listener:
            self._key_listener.stop()
            self._key_listener = None

    def seconds_since_hardware_input(self, now: Optional[float] = None) -> float:
        if self.last_hardware_ts == 0.0:
            return float("inf")
        t = time.monotonic() if now is None else now
        return max(0.0, t - self.last_hardware_ts)
