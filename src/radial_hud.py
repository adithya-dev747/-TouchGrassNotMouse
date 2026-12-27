"""Translucent click-through 8-slice GTA-style Radial Pie Menu HUD."""

from __future__ import annotations

import ctypes
import math
import queue
import threading
import tkinter as tk
from dataclasses import dataclass
from typing import Optional, Tuple

from .app_profiles import AppProfile, GENERAL_PROFILE

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

_TRANSPARENT_KEY = "#010101"


@dataclass
class RadialHUDState:
    visible: bool = False
    center_x: int = 960
    center_y: int = 540
    profile: AppProfile = GENERAL_PROFILE
    selected_idx: Optional[int] = None  # 0..7 or None (center cancel)
    dx: float = 0.0  # normalized stick vector [-1..1]
    dy: float = 0.0


class RadialMenuHUD:
    """Floating circular 8-slice radial menu centered around the cursor."""

    SIZE = 300
    OUTER_R = 132
    INNER_R = 44

    def __init__(self) -> None:
        self._queue: queue.Queue[RadialHUDState] = queue.Queue(maxsize=4)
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

    def update(self, state: RadialHUDState) -> None:
        try:
            while self._queue.full():
                self._queue.get_nowait()
            self._queue.put_nowait(state)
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

    def _draw(self, canvas: tk.Canvas, st: RadialHUDState) -> None:
        canvas.delete("all")
        cx = cy = self.SIZE // 2
        r_out = self.OUTER_R
        r_in = self.INNER_R

        # Draw 8 pie slices (slice 0 = North/Top, clockwise every 45 deg)
        # Tkinter arc angles: 0 deg = East (3 o'clock), counter-clockwise positive
        for i, act in enumerate(st.profile.slices):
            # Center angle of slice i in Tkinter coordinates: Top=90, NE=45, E=0, SE=-45 ...
            center_deg = 90.0 - i * 45.0
            start_deg = center_deg - 22.5
            is_sel = st.selected_idx == i

            fill = act.accent if is_sel else "#111827"
            outline = "#F8FAFC" if is_sel else "#334155"
            width = 2 if is_sel else 1

            canvas.create_arc(
                cx - r_out,
                cy - r_out,
                cx + r_out,
                cy + r_out,
                start=start_deg,
                extent=45.0,
                fill=fill,
                outline=outline,
                width=width,
                style=tk.PIESLICE,
            )

            # Label positioned at mid-radius
            rad = math.radians(center_deg)
            lr = (r_in + r_out) * 0.54
            lx = cx + math.cos(rad) * lr
            ly = cy - math.sin(rad) * lr
            txt_color = "#0B1120" if is_sel else "#E2E8F0"
            canvas.create_text(
                lx,
                ly,
                text=act.label,
                fill=txt_color,
                font=("Segoe UI", 8, "bold"),
            )

        # Inner center hub (cancel zone + profile badge)
        hub_fill = "#0F172A"
        hub_outline = "#38BDF8" if st.selected_idx is not None else "#64748B"
        canvas.create_oval(
            cx - r_in,
            cy - r_in,
            cx + r_in,
            cy + r_in,
            fill=hub_fill,
            outline=hub_outline,
            width=2,
        )

        center_text = (
            st.profile.slices[st.selected_idx].label
            if st.selected_idx is not None
            else f"{st.profile.name}\nCANCEL"
        )
        canvas.create_text(
            cx,
            cy,
            text=center_text,
            fill="#F8FAFC" if st.selected_idx is not None else "#94A3B8",
            font=("Segoe UI", 8, "bold"),
            justify="center",
        )

        # Live joystick indicator dot inside hub
        dot_x = cx + max(-1.0, min(1.0, st.dx)) * (r_in - 10)
        dot_y = cy + max(-1.0, min(1.0, st.dy)) * (r_in - 10)
        canvas.create_oval(dot_x - 4, dot_y - 4, dot_x + 4, dot_y + 4, fill="#38BDF8", outline="")

    def _run_tk(self) -> None:
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.92)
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

        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        is_shown = False

        def poll() -> None:
            nonlocal is_shown
            if self._stop_event.is_set():
                root.destroy()
                return

            latest: Optional[RadialHUDState] = None
            while not self._queue.empty():
                try:
                    latest = self._queue.get_nowait()
                except queue.Empty:
                    break

            if latest is not None:
                if latest.visible:
                    half = self.SIZE // 2
                    px = max(10, min(screen_w - self.SIZE - 10, latest.center_x - half))
                    py = max(10, min(screen_h - self.SIZE - 10, latest.center_y - half))
                    root.geometry(f"{self.SIZE}x{self.SIZE}+{px}+{py}")
                    self._draw(canvas, latest)
                    if not is_shown:
                        root.deiconify()
                        self._make_click_through(root)
                        is_shown = True
                elif is_shown:
                    root.withdraw()
                    is_shown = False

            root.after(25, poll)

        root.after(25, poll)
        root.mainloop()
