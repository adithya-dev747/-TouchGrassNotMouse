"""Zero-dependency Windows foreground app detector & App-Aware Radial Menu profiles."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import List, Tuple

# Windows Virtual-Key (VK) codes
VK_TAB = 0x09
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_LWIN = 0x5B
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PLAY_PAUSE = 0xB3

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

# Proper 64-bit Win32 handle signatures (prevents 32-bit handle truncation)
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


@dataclass(frozen=True)
class RadialAction:
    label: str
    vk_combo: Tuple[int, ...]
    repeat: int = 1
    accent: str = "#38BDF8"


@dataclass(frozen=True)
class AppProfile:
    name: str
    # 8 slices ordered clockwise starting from TOP (North):
    # [0: N, 1: NE, 2: E, 3: SE, 4: S, 5: SW, 6: W, 7: NW]
    slices: Tuple[RadialAction, ...]


YOUTUBE_PROFILE = AppProfile(
    name="YOUTUBE",
    slices=(
        RadialAction("PLAY/PAUSE", (VK_MEDIA_PLAY_PAUSE,), accent="#34D399"),
        RadialAction("VOL +", (VK_VOLUME_UP,), repeat=3, accent="#38BDF8"),
        RadialAction("+10s", (ord("L"),), accent="#60A5FA"),
        RadialAction("NEXT", (VK_SHIFT, ord("N")), accent="#A78BFA"),
        RadialAction("MUTE", (VK_VOLUME_MUTE,), accent="#F87171"),
        RadialAction("FULLSCRN", (ord("F"),), accent="#FBBF24"),
        RadialAction("-10s", (ord("J"),), accent="#60A5FA"),
        RadialAction("VOL -", (VK_VOLUME_DOWN,), repeat=3, accent="#38BDF8"),
    ),
)

MEDIA_PROFILE = AppProfile(
    name="MEDIA",
    slices=(
        RadialAction("PLAY/PAUSE", (VK_MEDIA_PLAY_PAUSE,), accent="#34D399"),
        RadialAction("VOL +", (VK_VOLUME_UP,), repeat=3, accent="#38BDF8"),
        RadialAction("SEEK +", (VK_RIGHT,), accent="#60A5FA"),
        RadialAction("NEXT", (VK_MEDIA_NEXT_TRACK,), accent="#A78BFA"),
        RadialAction("MUTE", (VK_VOLUME_MUTE,), accent="#F87171"),
        RadialAction("VOICE", (VK_LWIN, ord("H")), accent="#FBBF24"),
        RadialAction("SEEK -", (VK_LEFT,), accent="#60A5FA"),
        RadialAction("VOL -", (VK_VOLUME_DOWN,), repeat=3, accent="#38BDF8"),
    ),
)

BROWSER_PROFILE = AppProfile(
    name="BROWSER",
    slices=(
        RadialAction("VOICE", (VK_LWIN, ord("H")), accent="#34D399"),
        RadialAction("NEXT TAB", (VK_CONTROL, VK_TAB), accent="#38BDF8"),
        RadialAction("FORWARD", (VK_MENU, VK_RIGHT), accent="#60A5FA"),
        RadialAction("NEW TAB", (VK_CONTROL, ord("T")), accent="#A78BFA"),
        RadialAction("CLOSE TAB", (VK_CONTROL, ord("W")), accent="#F87171"),
        RadialAction("REFRESH", (VK_CONTROL, ord("R")), accent="#FBBF24"),
        RadialAction("BACK", (VK_MENU, VK_LEFT), accent="#60A5FA"),
        RadialAction("PREV TAB", (VK_CONTROL, VK_SHIFT, VK_TAB), accent="#38BDF8"),
    ),
)

SLIDES_PROFILE = AppProfile(
    name="SLIDES",
    slices=(
        RadialAction("START", (0x74,), accent="#34D399"),          # F5
        RadialAction("VOL +", (VK_VOLUME_UP,), repeat=3, accent="#38BDF8"),
        RadialAction("NEXT SLIDE", (VK_RIGHT,), accent="#60A5FA"),
        RadialAction("BLACKOUT", (ord("B"),), accent="#A78BFA"),
        RadialAction("EXIT SHOW", (0x1B,), accent="#F87171"),      # Esc
        RadialAction("VOICE", (VK_LWIN, ord("H")), accent="#FBBF24"),
        RadialAction("PREV SLIDE", (VK_LEFT,), accent="#60A5FA"),
        RadialAction("VOL -", (VK_VOLUME_DOWN,), repeat=3, accent="#38BDF8"),
    ),
)

GENERAL_PROFILE = AppProfile(
    name="GENERAL",
    slices=(
        RadialAction("VOICE", (VK_LWIN, ord("H")), accent="#34D399"),
        RadialAction("VOL +", (VK_VOLUME_UP,), repeat=3, accent="#38BDF8"),
        RadialAction("COPY", (VK_CONTROL, ord("C")), accent="#60A5FA"),
        RadialAction("PASTE", (VK_CONTROL, ord("V")), accent="#A78BFA"),
        RadialAction("MUTE", (VK_VOLUME_MUTE,), accent="#F87171"),
        RadialAction("UNDO", (VK_CONTROL, ord("Z")), accent="#FBBF24"),
        RadialAction("ALT+TAB", (VK_MENU, VK_TAB), accent="#60A5FA"),
        RadialAction("VOL -", (VK_VOLUME_DOWN,), repeat=3, accent="#38BDF8"),
    ),
)


def get_active_window_info() -> Tuple[str, str]:
    """Return (process_name_lower, window_title_lower) for the Windows foreground app."""
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return "", ""

        # Window title
        length = _user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.lower()

        # Process executable name
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        if pid.value:
            hproc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if hproc:
                try:
                    size = wintypes.DWORD(260)
                    pbuf = ctypes.create_unicode_buffer(260)
                    if _kernel32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(size)):
                        proc_name = pbuf.value.rsplit("\\", 1)[-1].lower()
                finally:
                    _kernel32.CloseHandle(hproc)
        return proc_name, title
    except Exception:
        return "", ""


def detect_profile(proc_name: str = "", title: str = "") -> AppProfile:
    """Select the best radial menu profile for the active app."""
    if not proc_name and not title:
        proc_name, title = get_active_window_info()

    if "youtube" in title:
        return YOUTUBE_PROFILE

    if any(k in proc_name for k in ("spotify", "vlc", "mpv", "wmplayer", "music")) or any(
        k in title for k in ("spotify", "netflix", "prime video", "vlc media")
    ):
        return MEDIA_PROFILE

    if "powerpnt" in proc_name or any(k in title for k in ("powerpoint", "google slides", "canva")):
        return SLIDES_PROFILE

    if any(k in proc_name for k in ("chrome", "msedge", "firefox", "brave", "opera", "arc")):
        return BROWSER_PROFILE

    return GENERAL_PROFILE
