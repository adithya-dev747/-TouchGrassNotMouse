"""Sleek translucent click-through corner HUD pill for Windows."""

from __future__ import annotations

import ctypes
import queue
import threading
import tkinter as tk
from typing import Optional

from .state_machine import AirState, StateSnapshot

_STATE_THEME = {
    AirState.OFF: ("#18181B", "#71717A", "#3F3F46"),
    AirState.LOCKED: ("#2A1215", "#F87171", "#7F1D1D"),
    AirState.SLEEPING: ("#0F172A", "#60A5FA", "#1E3A5F"),
    AirState.PAUSED: ("#271F0E", "#FBBF24", "#78350F"),
    AirState.ACTIVE: ("#0B2920", "#34D399", "#065F46"),
}

_ACTION_ACCENTS = {
    "LEFT CLICK": "#38BDF8",
    "RIGHT CLICK": "#C084FC",
    "DRAGGING": "#F59E0B",
    "SCROLL": "#818CF8",
    "SCROLL READY": "#818CF8",
    "SCROLL HOLD": "#818CF8",
    "SCROLL UP": "#818CF8",
    "SCROLL DOWN": "#818CF8",
    "ZOOM IN": "#34D399",
    "ZOOM OUT": "#FBBF24",
    "ZOOM HOLD": "#34D399",
    "ZOOM READY": "#34D399",
    "PINCH": "#38BDF8",
}

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080


class StatusHUD:
    """Runs a tiny always-on-top, click-through dark-glass status pill."""

    def __init__(self, visible: bool = True) -> None:
        self._visible = visible
        self._queue: queue.Queue[Optional[StateSnapshot]] = queue.Queue(maxsize=4)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._vis_changed = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_tk, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def set_visible(self, visible: bool) -> None:
        self._visible = visible
        self._vis_changed.set()

    def update(self, snap: StateSnapshot) -> None:
        try:
            while self._queue.full():
                self._queue.get_nowait()
            self._queue.put_nowait(snap)
        except (queue.Empty, queue.Full):
            pass

    @staticmethod
    def _make_click_through(root: tk.Tk) -> None:
        try:
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            if not hwnd:
                hwnd = root.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        except Exception:
            pass

    def _run_tk(self) -> None:
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.90)
        root.configure(bg="#1E3A5F")

        pill_w, pill_h = 250, 48
        screen_w = root.winfo_screenwidth()
        x_pos = screen_w - pill_w - 20
        y_pos = 18
        root.geometry(f"{pill_w}x{pill_h}+{x_pos}+{y_pos}")

        border = tk.Frame(root, bg="#1E3A5F", padx=1, pady=1)
        border.pack(fill="both", expand=True)

        frame = tk.Frame(border, bg="#0F172A", padx=12, pady=6)
        frame.pack(fill="both", expand=True)

        dot = tk.Label(frame, text="●", font=("Segoe UI", 13, "bold"), bg="#0F172A", fg="#60A5FA")
        dot.pack(side="left", padx=(0, 8))

        text_box = tk.Frame(frame, bg="#0F172A")
        text_box.pack(side="left", fill="both", expand=True)

        title_lbl = tk.Label(
            text_box,
            text="AIRCONTROL · LOCKED",
            font=("Segoe UI", 8, "bold"),
            bg="#0F172A",
            fg="#F1F5F9",
            anchor="w",
        )
        title_lbl.pack(fill="x")

        sub_lbl = tk.Label(
            text_box,
            text="Starting...",
            font=("Segoe UI", 8),
            bg="#0F172A",
            fg="#94A3B8",
            anchor="w",
        )
        sub_lbl.pack(fill="x")

        root.update_idletasks()
        self._make_click_through(root)

        if not self._visible:
            root.withdraw()

        def poll() -> None:
            if self._stop_event.is_set():
                root.destroy()
                return

            if self._vis_changed.is_set():
                self._vis_changed.clear()
                if self._visible:
                    root.deiconify()
                    self._make_click_through(root)
                else:
                    root.withdraw()

            latest: Optional[StateSnapshot] = None
            while not self._queue.empty():
                try:
                    latest = self._queue.get_nowait()
                except queue.Empty:
                    break

            if latest is not None:
                bg, accent, brd = _STATE_THEME.get(latest.state, ("#0F172A", "#60A5FA", "#1E3A5F"))
                action_accent = _ACTION_ACCENTS.get(latest.gesture_label, accent)
                border.configure(bg=action_accent if latest.gesture_label in _ACTION_ACCENTS else brd)
                for widget in (root, frame, text_box, dot, title_lbl, sub_lbl):
                    widget.configure(bg=bg)
                dot.configure(fg=action_accent)
                lock_tag = " [LOCKED]" if not latest.owner_verified and latest.state != AirState.OFF else ""
                title_lbl.configure(text=f"AIRCONTROL · {latest.state.value}{lock_tag}")
                mode_tag = "COEXIST" if latest.mode == "coexist" else "HANDS-ONLY"
                sub_lbl.configure(text=f"{latest.gesture_label}  ·  {mode_tag}", fg=action_accent if latest.gesture_label in _ACTION_ACCENTS else "#94A3B8")

            root.after(45, poll)

        root.after(45, poll)
        root.mainloop()
