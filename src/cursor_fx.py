"""Lightweight click-through glowing cursor ripple FX for clicks & zoom."""

from __future__ import annotations

import ctypes
import queue
import threading
import tkinter as tk
from dataclasses import dataclass
from typing import Optional

from .win_input import get_cursor_pos

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

_TRANSPARENT_KEY = "#010101"


@dataclass
class RippleEvent:
    x: int
    y: int
    color: str
    label: str = ""


class CursorFX:
    """Draws a brief expanding glowing ring around the cursor on click/zoom."""

    SIZE = 96

    def __init__(self) -> None:
        self._queue: queue.Queue[RippleEvent] = queue.Queue(maxsize=8)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_tk, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def trigger(self, color: str = "#38BDF8", label: str = "") -> None:
        x, y = get_cursor_pos()
        try:
            self._queue.put_nowait(RippleEvent(x=x, y=y, color=color, label=label))
        except queue.Full:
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
        root.attributes("-alpha", 0.85)
        root.attributes("-transparentcolor", _TRANSPARENT_KEY)
        root.configure(bg=_TRANSPARENT_KEY)

        canvas = tk.Canvas(
            root,
            width=self.SIZE,
            height=self.SIZE,
            bg=_TRANSPARENT_KEY,
            highlightthickness=0,
        )
        canvas.pack()

        root.update_idletasks()
        self._make_click_through(root)
        root.withdraw()

        active_ev: Optional[RippleEvent] = None
        frame_idx = 0
        total_frames = 8
        is_shown = False

        def poll() -> None:
            nonlocal active_ev, frame_idx, is_shown
            if self._stop_event.is_set():
                root.destroy()
                return

            while not self._queue.empty():
                try:
                    active_ev = self._queue.get_nowait()
                    frame_idx = 0
                except queue.Empty:
                    break

            if active_ev is not None:
                if frame_idx >= total_frames:
                    active_ev = None
                    if is_shown:
                        root.withdraw()
                        is_shown = False
                else:
                    half = self.SIZE // 2
                    root.geometry(f"{self.SIZE}x{self.SIZE}+{active_ev.x - half}+{active_ev.y - half}")
                    canvas.delete("all")
                    t = (frame_idx + 1) / total_frames
                    r = int(10 + t * 28)
                    w = max(1, int(4 * (1.0 - t * 0.7)))
                    canvas.create_oval(
                        half - r,
                        half - r,
                        half + r,
                        half + r,
                        outline=active_ev.color,
                        width=w,
                    )
                    if active_ev.label:
                        canvas.create_text(
                            half,
                            half - r - 8,
                            text=active_ev.label,
                            fill=active_ev.color,
                            font=("Segoe UI", 8, "bold"),
                        )
                    if not is_shown:
                        root.deiconify()
                        self._make_click_through(root)
                        is_shown = True
                    frame_idx += 1

            root.after(22, poll)

        root.after(22, poll)
        root.mainloop()
