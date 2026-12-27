"""System tray controller and global master kill-switch hotkey (Ctrl+Alt+A)."""

from __future__ import annotations

import threading
from typing import Callable, Optional

import pystray
from PIL import Image, ImageDraw
from pynput import keyboard

from .config import Config
from .state_machine import AirState


def _make_tray_icon(color: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((6, 6, 58, 58), fill="#111827", outline=color, width=5)
    draw.ellipse((22, 22, 42, 42), fill=color)
    return img


_STATE_ICON_COLORS = {
    AirState.OFF: "#9CA3AF",
    AirState.LOCKED: "#F87171",
    AirState.SLEEPING: "#60A5FA",
    AirState.PAUSED: "#FBBF24",
    AirState.ACTIVE: "#34D399",
}


class AirTrayController:
    """Manages Windows system tray menu and global hotkey."""

    def __init__(
        self,
        config: Config,
        on_toggle_camera: Callable[[], None],
        on_set_mode: Callable[[str], None],
        on_set_cursor_mode: Callable[[str], None],
        on_set_control_profile: Callable[[str], None],
        on_toggle_hud: Callable[[], None],
        on_toggle_preview: Callable[[], None],
        on_re_enroll: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self.config = config
        self._on_toggle_camera = on_toggle_camera
        self._on_set_mode = on_set_mode
        self._on_set_cursor_mode = on_set_cursor_mode
        self._on_set_control_profile = on_set_control_profile
        self._on_toggle_hud = on_toggle_hud
        self._on_toggle_preview = on_toggle_preview
        self._on_re_enroll = on_re_enroll
        self._on_quit = on_quit

        self._icon: Optional[pystray.Icon] = None
        self._hotkeys: Optional[keyboard.GlobalHotKeys] = None
        self._last_state: Optional[AirState] = None

    def _build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(
                "Toggle Camera ON/OFF (Ctrl+Alt+A)",
                lambda icon, item: self._on_toggle_camera(),
                default=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Profile: Pointer & Mouse",
                lambda icon, item: self._on_set_control_profile("pointer"),
                checked=lambda item: self.config.control_profile == "pointer",
                radio=True,
            ),
            pystray.MenuItem(
                "Profile: Media & Slides Remote",
                lambda icon, item: self._on_set_control_profile("media_slides"),
                checked=lambda item: self.config.control_profile == "media_slides",
                radio=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Mode: Coexist (Mouse/KB Wins)",
                lambda icon, item: self._on_set_mode("coexist"),
                checked=lambda item: self.config.mode == "coexist",
                radio=True,
            ),
            pystray.MenuItem(
                "Mode: AirControl-Only (Hands-Free)",
                lambda icon, item: self._on_set_mode("hands_only"),
                checked=lambda item: self.config.mode == "hands_only",
                radio=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Cursor: Desk-Anchored (Relative)",
                lambda icon, item: self._on_set_cursor_mode("relative"),
                checked=lambda item: self.config.cursor_mode == "relative",
                radio=True,
            ),
            pystray.MenuItem(
                "Cursor: Absolute Screen",
                lambda icon, item: self._on_set_cursor_mode("absolute"),
                checked=lambda item: self.config.cursor_mode == "absolute",
                radio=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Show Status HUD",
                lambda icon, item: self._on_toggle_hud(),
                checked=lambda item: self.config.show_hud,
            ),
            pystray.MenuItem(
                "Debug Camera Preview",
                lambda icon, item: self._on_toggle_preview(),
                checked=lambda item: self.config.show_debug_preview,
            ),
            pystray.MenuItem(
                "Re-Enroll Owner Face...",
                lambda icon, item: threading.Thread(target=self._on_re_enroll, daemon=True).start(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit AirControl", lambda icon, item: self._quit()),
        )

    def _quit(self) -> None:
        self.stop_hotkeys()
        self._on_quit()
        if self._icon:
            self._icon.stop()

    def start_hotkeys(self) -> None:
        try:
            self._hotkeys = keyboard.GlobalHotKeys({self.config.hotkey: self._on_toggle_camera})
            self._hotkeys.daemon = True
            self._hotkeys.start()
        except Exception as exc:
            print(f"[AirControl] Warning: Could not register global hotkey {self.config.hotkey}: {exc}")

    def stop_hotkeys(self) -> None:
        if self._hotkeys:
            self._hotkeys.stop()
            self._hotkeys = None

    def update_state(self, state: AirState) -> None:
        if state == self._last_state or self._icon is None:
            return
        self._last_state = state
        color = _STATE_ICON_COLORS.get(state, "#60A5FA")
        self._icon.icon = _make_tray_icon(color)
        self._icon.title = f"AirControl — {state.value}"

    def run(self) -> None:
        """Start the tray icon event loop (blocking on main thread)."""
        self.start_hotkeys()
        self._icon = pystray.Icon(
            "AirControl",
            _make_tray_icon("#60A5FA"),
            "AirControl",
            menu=self._build_menu(),
        )
        self._icon.run()
