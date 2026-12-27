"""Full-screen click-through JARVIS / Iron Man Mark 85 Visor HUD (standalone subprocess).

Runs in its own isolated process so it NEVER conflicts with AirControl's Tkinter thread
and costs 0% CPU when not suited up. Completely click-through so you control Windows
right through Tony Stark's visor.
"""

from __future__ import annotations

import ctypes
import math
import sys
import time
import tkinter as tk
from ctypes import wintypes

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

_TRANSPARENT_KEY = "#010101"


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", wintypes.BYTE),
        ("BatteryLifePercent", wintypes.BYTE),
        ("SystemStatusFlag", wintypes.BYTE),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def _get_battery_pct() -> int:
    st = _SYSTEM_POWER_STATUS()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
        if 0 <= st.BatteryLifePercent <= 100:
            return int(st.BatteryLifePercent)
    return 100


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


def main() -> None:
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.88)
    root.attributes("-transparentcolor", _TRANSPARENT_KEY)
    root.configure(bg=_TRANSPARENT_KEY)

    w = root.winfo_screenwidth()
    h = root.winfo_screenheight()
    root.geometry(f"{w}x{h}+0+0")

    canvas = tk.Canvas(root, width=w, height=h, bg=_TRANSPARENT_KEY, highlightthickness=0)
    canvas.pack(fill="both", expand=True)

    root.update_idletasks()
    _make_click_through(root)

    start_ts = time.monotonic()
    cx, cy = w // 2, h // 2
    bat = _get_battery_pct()
    last_bat_ts = start_ts

    def tick() -> None:
        nonlocal bat, last_bat_ts
        now = time.monotonic()
        elapsed = now - start_ts
        if now - last_bat_ts > 5.0:
            bat = _get_battery_pct()
            last_bat_ts = now

        canvas.delete("all")

        # --- PHASE 1 (0.0s -> 1.10s): Sleek Dark-Metallic Visor Lock-In & Holographic Boot ---
        if elapsed < 1.10:
            p = min(1.0, elapsed / 0.50)
            eased = 1.0 - (1.0 - p) ** 3
            shutter_h = int((h * 0.50) * eased)
            if elapsed < 0.62:
                # Sleek dark titanium armor shutters with glowing cyan seam edge
                canvas.create_rectangle(0, 0, w, shutter_h, fill="#0B1120", outline="")
                canvas.create_line(0, shutter_h, w, shutter_h, fill="#38BDF8", width=3)
                canvas.create_rectangle(0, h - shutter_h, w, h, fill="#0B1120", outline="")
                canvas.create_line(0, h - shutter_h, w, h - shutter_h, fill="#38BDF8", width=3)
                # Subtle crimson-gold accent bevel bars near edges
                canvas.create_line(w * 0.25, shutter_h - 6, w * 0.75, shutter_h - 6, fill="#B91C1C", width=2)
                canvas.create_line(w * 0.25, h - shutter_h + 6, w * 0.75, h - shutter_h + 6, fill="#B91C1C", width=2)
            else:
                # Holographic cyan iris expansion + Mark 85 boot readout
                flash_p = (elapsed - 0.62) / 0.48
                for mult, col in ((0.45, "#38BDF8"), (0.30, "#0284C7"), (0.18, "#7DD3FC")):
                    r = int(30 + flash_p * (w * mult))
                    canvas.create_oval(
                        cx - r, cy - r, cx + r, cy + r,
                        outline=col, width=max(1, int(5 * (1.0 - flash_p))),
                    )
                canvas.create_text(
                    cx, cy, text="J.A.R.V.I.S.  //  MARK LXXXV ONLINE",
                    fill="#E0F2FE", font=("Consolas", 18, "bold"),
                )
            root.after(20, tick)
            return

        # --- PHASE 2: Live Translucent JARVIS Visor HUD ---
        boot_fade = min(1.0, (elapsed - 1.15) / 0.5)
        angle = (elapsed * 42.0) % 360.0

        # Curved visor armor vignette frame (top/bottom subtle crimson-gold trim)
        canvas.create_polygon(
            0, 0, w, 0, w, 18, w * 0.72, 28, w * 0.28, 28, 0, 18,
            fill="#450A0A", outline="#0284C7", width=1,
        )
        canvas.create_polygon(
            0, h, w, h, w, h - 18, w * 0.75, h - 26, w * 0.25, h - 26, 0, h - 18,
            fill="#450A0A", outline="#0284C7", width=1,
        )

        # Left & Right Holographic Curved Visor Arcs
        arc_pad = 36
        canvas.create_arc(
            arc_pad, 70, 260, h - 70, start=115, extent=130, style=tk.ARC, outline="#0EA5E9", width=2
        )
        canvas.create_arc(
            arc_pad + 14, 110, 240, h - 110, start=130, extent=100, style=tk.ARC, outline="#38BDF8", width=1
        )
        canvas.create_arc(
            w - 260, 70, w - arc_pad, h - 70, start=-65, extent=130, style=tk.ARC, outline="#0EA5E9", width=2
        )
        canvas.create_arc(
            w - 240, 110, w - arc_pad - 14, h - 110, start=-50, extent=100, style=tk.ARC, outline="#38BDF8", width=1
        )

        # Rotating Arc Reactor Power Ring (Bottom-Left Telemetry Hub)
        rx, ry = 128, h - 122
        for rad, start_a, ext, col, lw in (
            (54, angle, 110, "#38BDF8", 2),
            (54, angle + 180, 110, "#38BDF8", 2),
            (42, -angle * 1.4, 240, "#0284C7", 2),
            (28, angle * 2.0, 160, "#7DD3FC", 1),
        ):
            canvas.create_arc(
                rx - rad, ry - rad, rx + rad, ry + rad,
                start=start_a, extent=ext, style=tk.ARC, outline=col, width=lw,
            )
        canvas.create_text(rx, ry - 6, text=f"{bat}%", fill="#E0F2FE", font=("Consolas", 13, "bold"))
        canvas.create_text(rx, ry + 12, text="ARC PWR", fill="#38BDF8", font=("Consolas", 7, "bold"))

        # Top-Left System Status Block
        canvas.create_text(
            74, 52, text="STARK INDUSTRIES // MARK LXXXV", fill="#38BDF8",
            font=("Consolas", 10, "bold"), anchor="w",
        )
        canvas.create_text(
            74, 70, text="NEURAL HAND-LINK: ENGAGED   |   OWNER LOCK: VERIFIED",
            fill="#7DD3FC", font=("Consolas", 8), anchor="w",
        )

        # Bottom-Right Clock & Targeting Telemetry
        tx, ty = w - 145, h - 122
        for rad, start_a, ext, col in (
            (48, -angle, 95, "#38BDF8"),
            (48, -angle + 180, 95, "#38BDF8"),
            (34, angle * 1.3, 210, "#0284C7"),
        ):
            canvas.create_arc(
                tx - rad, ty - rad, tx + rad, ty + rad,
                start=start_a, extent=ext, style=tk.ARC, outline=col, width=2,
            )
        now_str = time.strftime("%H:%M:%S")
        canvas.create_text(tx, ty - 5, text=now_str, fill="#E0F2FE", font=("Consolas", 10, "bold"))
        canvas.create_text(tx, ty + 12, text="JARVIS HUD", fill="#38BDF8", font=("Consolas", 7, "bold"))

        # Subtle center-top compass ticks
        for offset in range(-5, 6):
            x_tick = cx + offset * 34
            tick_h = 10 if offset == 0 else 5
            canvas.create_line(x_tick, 28, x_tick, 28 + tick_h, fill="#38BDF8", width=1)
        canvas.create_text(cx, 48, text="2 FISTS TO DISENGAGE SUIT", fill="#38BDF8", font=("Consolas", 8))

        # Subtle scanning line sweeping vertically
        scan_y = int((elapsed * 90.0) % h)
        canvas.create_line(80, scan_y, w - 80, scan_y, fill="#0369A1", width=1)

        root.after(30, tick)

    root.after(15, tick)
    root.mainloop()


if __name__ == "__main__":
    main()
