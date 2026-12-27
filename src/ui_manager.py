"""Unified single-thread Tkinter UI manager for AirControl.

Hosts ALL windows on ONE tk.Tk() root (via tk.Toplevel) on a single dedicated UI
thread, eliminating Windows Tcl/Tk multi-thread crashes and invisible overlays:
  1. Top-right translucent click-through Status Pill
  2. Floating 8-slice GTA-style Radial Pie Menu HUD
  3. Glowing Click & Zoom Cursor Ripple FX
  4. On-demand Dark-Mode Live Settings & Tuning Window
"""

from __future__ import annotations

import ctypes
import math
import queue
import threading
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk
from typing import Callable, Optional

from .app_profiles import AppProfile, GENERAL_PROFILE
from .config import Config
from .radial_hud import RadialHUDState
from .settings_ui import is_autostart_enabled, set_autostart
from .state_machine import AirState, StateSnapshot
from .win_input import get_cursor_pos

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

_TRANSPARENT_KEY = "#010101"
_PIN_POSES = ["THUMBS_UP", "PEACE", "THREE", "ROCK", "FIST", "PALM"]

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


@dataclass
class _RippleEvent:
    x: int
    y: int
    color: str
    label: str = ""


def _make_click_through(win: tk.Toplevel) -> None:
    try:
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        if not hwnd:
            hwnd = win.winfo_id()
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    except Exception:
        pass


class AirUIManager:
    """Thread-safe facade owning all AirControl overlays on one Tkinter thread."""

    RADIAL_SIZE = 300
    RADIAL_OUTER_R = 132
    RADIAL_INNER_R = 44
    RIPPLE_SIZE = 96

    def __init__(self, config: Config, on_settings_apply: Callable[[], None]) -> None:
        self.config = config
        self.on_settings_apply = on_settings_apply

        self._hud_visible = config.show_hud
        self._hud_vis_dirty = threading.Event()
        self._open_settings_req = threading.Event()
        self._stop_event = threading.Event()

        self._status_q: queue.Queue[StateSnapshot] = queue.Queue(maxsize=4)
        self._radial_q: queue.Queue[RadialHUDState] = queue.Queue(maxsize=4)
        self._ripple_q: queue.Queue[_RippleEvent] = queue.Queue(maxsize=8)

        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_ui, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1.0)

    # --- Thread-safe public methods matching StatusHUD / RadialMenuHUD / CursorFX / SettingsWindow ---

    def set_hud_visible(self, visible: bool) -> None:
        self._hud_visible = visible
        self._hud_vis_dirty.set()

    def update_status(self, snap: StateSnapshot) -> None:
        try:
            while self._status_q.full():
                self._status_q.get_nowait()
            self._status_q.put_nowait(snap)
        except (queue.Empty, queue.Full):
            pass

    def update_radial(self, state: RadialHUDState) -> None:
        try:
            while self._radial_q.full():
                self._radial_q.get_nowait()
            self._radial_q.put_nowait(state)
        except (queue.Empty, queue.Full):
            pass

    def trigger_ripple(self, color: str = "#38BDF8", label: str = "") -> None:
        x, y = get_cursor_pos()
        try:
            self._ripple_q.put_nowait(_RippleEvent(x=x, y=y, color=color, label=label))
        except queue.Full:
            pass

    def open_settings(self) -> None:
        self._open_settings_req.set()

    # Lightweight adapter views so GestureEngine can call .update() / .trigger() directly
    class _RadialAdapter:
        def __init__(self, mgr: "AirUIManager") -> None:
            self._mgr = mgr

        def update(self, state: RadialHUDState) -> None:
            self._mgr.update_radial(state)

    class _RippleAdapter:
        def __init__(self, mgr: "AirUIManager") -> None:
            self._mgr = mgr

        def trigger(self, color: str = "#38BDF8", label: str = "") -> None:
            self._mgr.trigger_ripple(color, label)

    @property
    def radial_adapter(self) -> "_RadialAdapter":
        return self._RadialAdapter(self)

    @property
    def ripple_adapter(self) -> "_RippleAdapter":
        return self._RippleAdapter(self)

    # --- Internal UI Thread ---

    def _draw_radial(self, canvas: tk.Canvas, st: RadialHUDState) -> None:
        canvas.delete("all")
        cx = cy = self.RADIAL_SIZE // 2
        r_out = self.RADIAL_OUTER_R
        r_in = self.RADIAL_INNER_R

        for i, act in enumerate(st.profile.slices):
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

            rad = math.radians(center_deg)
            lr = (r_in + r_out) * 0.54
            lx = cx + math.cos(rad) * lr
            ly = cy - math.sin(rad) * lr
            txt_color = "#0B1120" if is_sel else "#E2E8F0"
            canvas.create_text(lx, ly, text=act.label, fill=txt_color, font=("Segoe UI", 8, "bold"))

        hub_outline = "#38BDF8" if st.selected_idx is not None else "#64748B"
        canvas.create_oval(
            cx - r_in, cy - r_in, cx + r_in, cy + r_in, fill="#0F172A", outline=hub_outline, width=2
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
        dot_x = cx + max(-1.0, min(1.0, st.dx)) * (r_in - 10)
        dot_y = cy + max(-1.0, min(1.0, st.dy)) * (r_in - 10)
        canvas.create_oval(dot_x - 4, dot_y - 4, dot_x + 4, dot_y + 4, fill="#38BDF8", outline="")

    def _build_settings_toplevel(self, root: tk.Tk) -> tk.Toplevel:
        win = tk.Toplevel(root)
        win.title("AirControl v2.0 — Live Settings")
        win.geometry("430x560")
        win.resizable(False, False)
        win.configure(bg="#0F172A")
        win.attributes("-topmost", True)

        style = ttk.Style(win)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TCombobox", fieldbackground="#1E293B", background="#1E293B", foreground="#F8FAFC")

        def heading(text: str) -> None:
            tk.Label(win, text=text, bg="#0F172A", fg="#38BDF8", font=("Segoe UI", 9, "bold"), anchor="w").pack(
                fill="x", padx=20, pady=(14, 4)
            )

        def add_slider(label: str, from_: float, to: float, res: float, initial: float, cb: Callable[[float], None]):
            row = tk.Frame(win, bg="#0F172A")
            row.pack(fill="x", padx=20, pady=3)
            val_var = tk.StringVar(value=f"{initial:.2f}" if res < 1 else f"{int(initial)}")
            tk.Label(row, text=label, bg="#0F172A", fg="#E2E8F0", font=("Segoe UI", 9)).pack(side="left")
            tk.Label(row, textvariable=val_var, bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 9, "bold")).pack(
                side="right"
            )

            def _on_move(v: str) -> None:
                fv = float(v)
                val_var.set(f"{fv:.2f}" if res < 1 else f"{int(fv)}")
                cb(fv)
                self.on_settings_apply()

            s = tk.Scale(
                win,
                from_=from_,
                to=to,
                resolution=res,
                orient="horizontal",
                showvalue=False,
                bg="#0F172A",
                fg="#38BDF8",
                troughcolor="#1E293B",
                activebackground="#38BDF8",
                highlightthickness=0,
                command=_on_move,
            )
            s.set(initial)
            s.pack(fill="x", padx=20)

        tk.Label(
            win,
            text="AirControl v2.0 — Live Tuning",
            bg="#0F172A",
            fg="#F8FAFC",
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(16, 2))

        heading("POINTER & SMOOTHNESS")
        add_slider(
            "Pointer Speed",
            1500,
            6500,
            100,
            self.config.relative_sensitivity,
            lambda v: setattr(self.config, "relative_sensitivity", v),
        )
        add_slider(
            "Responsiveness (One Euro Beta)",
            0.05,
            0.60,
            0.05,
            self.config.one_euro_beta,
            lambda v: setattr(self.config, "one_euro_beta", v),
        )
        add_slider(
            "Pinch Sensitivity (Higher = Easier Click)",
            0.22,
            0.45,
            0.01,
            self.config.pinch_press_threshold,
            lambda v: (
                setattr(self.config, "pinch_press_threshold", v),
                setattr(self.config, "pinch_release_threshold", round(v + 0.12, 2)),
            ),
        )

        heading("OWNER SECURITY & UNLOCK PIN")
        add_slider(
            "Face Match Strictness",
            0.65,
            0.92,
            0.01,
            self.config.owner_similarity_threshold,
            lambda v: setattr(self.config, "owner_similarity_threshold", v),
        )

        pin_row = tk.Frame(win, bg="#0F172A")
        pin_row.pack(fill="x", padx=20, pady=6)
        tk.Label(pin_row, text="Secret Unlock PIN:", bg="#0F172A", fg="#E2E8F0", font=("Segoe UI", 9)).pack(side="left")
        seq = self.config.unlock_pin_sequence if len(self.config.unlock_pin_sequence) >= 2 else ["THUMBS_UP", "PEACE"]
        pin1 = tk.StringVar(value=seq[0])
        pin2 = tk.StringVar(value=seq[1])

        def _update_pin(_=None) -> None:
            self.config.unlock_pin_sequence = [pin1.get(), pin2.get()]
            self.on_settings_apply()

        cb2 = ttk.Combobox(pin_row, textvariable=pin2, values=_PIN_POSES, state="readonly", width=11)
        cb2.pack(side="right")
        cb2.bind("<<ComboboxSelected>>", _update_pin)
        tk.Label(pin_row, text=" -> ", bg="#0F172A", fg="#38BDF8", font=("Segoe UI", 9, "bold")).pack(side="right")
        cb1 = ttk.Combobox(pin_row, textvariable=pin1, values=_PIN_POSES, state="readonly", width=11)
        cb1.pack(side="right")
        cb1.bind("<<ComboboxSelected>>", _update_pin)

        heading("WINDOWS INTEGRATION")
        auto_var = tk.BooleanVar(value=is_autostart_enabled())
        tk.Checkbutton(
            win,
            text="Start AirControl silently with Windows",
            variable=auto_var,
            command=lambda: set_autostart(auto_var.get()),
            bg="#0F172A",
            fg="#E2E8F0",
            selectcolor="#1E293B",
            activebackground="#0F172A",
            activeforeground="#38BDF8",
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=20, pady=4)

        status_lbl = tk.Label(win, text="Changes apply live immediately.", bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 8))
        status_lbl.pack(fill="x", padx=20, pady=(12, 4))

        def _save() -> None:
            self.config.save()
            status_lbl.configure(text="Saved to config.json!", fg="#34D399")

        btn_row = tk.Frame(win, bg="#0F172A")
        btn_row.pack(fill="x", padx=20, pady=(4, 14))
        tk.Button(
            btn_row,
            text="Save Defaults",
            command=_save,
            bg="#0284C7",
            fg="#FFFFFF",
            activebackground="#0369A1",
            activeforeground="#FFFFFF",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=6,
        ).pack(side="left")
        tk.Button(
            btn_row,
            text="Close",
            command=win.destroy,
            bg="#1E293B",
            fg="#E2E8F0",
            activebackground="#334155",
            activeforeground="#FFFFFF",
            relief="flat",
            font=("Segoe UI", 9),
            padx=14,
            pady=6,
        ).pack(side="right")
        return win

    def _run_ui(self) -> None:
        root = tk.Tk()
        root.withdraw()

        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()

        # 1. Status Pill Toplevel
        pill = tk.Toplevel(root)
        pill.overrideredirect(True)
        pill.attributes("-topmost", True)
        pill.attributes("-alpha", 0.90)
        pill.configure(bg="#1E3A5F")
        pill_w, pill_h = 260, 48
        pill.geometry(f"{pill_w}x{pill_h}+{screen_w - pill_w - 20}+18")

        border = tk.Frame(pill, bg="#1E3A5F", padx=1, pady=1)
        border.pack(fill="both", expand=True)
        frame = tk.Frame(border, bg="#0F172A", padx=12, pady=6)
        frame.pack(fill="both", expand=True)
        dot = tk.Label(frame, text="●", font=("Segoe UI", 13, "bold"), bg="#0F172A", fg="#60A5FA")
        dot.pack(side="left", padx=(0, 8))
        text_box = tk.Frame(frame, bg="#0F172A")
        text_box.pack(side="left", fill="both", expand=True)
        title_lbl = tk.Label(
            text_box, text="AIRCONTROL · LOCKED", font=("Segoe UI", 8, "bold"), bg="#0F172A", fg="#F1F5F9", anchor="w"
        )
        title_lbl.pack(fill="x")
        sub_lbl = tk.Label(
            text_box, text="Starting...", font=("Segoe UI", 8), bg="#0F172A", fg="#94A3B8", anchor="w"
        )
        sub_lbl.pack(fill="x")
        pill.update_idletasks()
        _make_click_through(pill)
        if not self._hud_visible:
            pill.withdraw()

        # 2. Radial Pie Menu Toplevel
        radial = tk.Toplevel(root)
        radial.overrideredirect(True)
        radial.attributes("-topmost", True)
        radial.attributes("-alpha", 0.92)
        radial.attributes("-transparentcolor", _TRANSPARENT_KEY)
        radial.configure(bg=_TRANSPARENT_KEY)
        radial_canvas = tk.Canvas(
            radial, width=self.RADIAL_SIZE, height=self.RADIAL_SIZE, bg=_TRANSPARENT_KEY, highlightthickness=0
        )
        radial_canvas.pack()
        radial.update_idletasks()
        _make_click_through(radial)
        radial.withdraw()
        radial_shown = False

        # 3. Cursor Ripple FX Toplevel
        ripple = tk.Toplevel(root)
        ripple.overrideredirect(True)
        ripple.attributes("-topmost", True)
        ripple.attributes("-alpha", 0.85)
        ripple.attributes("-transparentcolor", _TRANSPARENT_KEY)
        ripple.configure(bg=_TRANSPARENT_KEY)
        ripple_canvas = tk.Canvas(
            ripple, width=self.RIPPLE_SIZE, height=self.RIPPLE_SIZE, bg=_TRANSPARENT_KEY, highlightthickness=0
        )
        ripple_canvas.pack()
        ripple.update_idletasks()
        _make_click_through(ripple)
        ripple.withdraw()
        ripple_shown = False
        active_ripple: Optional[_RippleEvent] = None
        ripple_frame = 0
        ripple_total = 8

        # 4. On-Demand Settings Toplevel reference
        settings_win: Optional[tk.Toplevel] = None

        def poll() -> None:
            nonlocal radial_shown, ripple_shown, active_ripple, ripple_frame, settings_win
            if self._stop_event.is_set():
                root.destroy()
                return

            # Status HUD visibility toggle
            if self._hud_vis_dirty.is_set():
                self._hud_vis_dirty.clear()
                if self._hud_visible:
                    pill.deiconify()
                    _make_click_through(pill)
                else:
                    pill.withdraw()

            # Open Settings window on request
            if self._open_settings_req.is_set():
                self._open_settings_req.clear()
                if settings_win is None or not settings_win.winfo_exists():
                    settings_win = self._build_settings_toplevel(root)
                else:
                    settings_win.lift()

            # Update Status Pill
            latest_status: Optional[StateSnapshot] = None
            while not self._status_q.empty():
                try:
                    latest_status = self._status_q.get_nowait()
                except queue.Empty:
                    break
            if latest_status is not None:
                bg, accent, brd = _STATE_THEME.get(latest_status.state, ("#0F172A", "#60A5FA", "#1E3A5F"))
                action_accent = _ACTION_ACCENTS.get(latest_status.gesture_label, accent)
                border.configure(bg=action_accent if latest_status.gesture_label in _ACTION_ACCENTS else brd)
                for w in (pill, frame, text_box, dot, title_lbl, sub_lbl):
                    w.configure(bg=bg)
                dot.configure(fg=action_accent)
                lock_tag = " [LOCKED]" if not latest_status.owner_verified and latest_status.state != AirState.OFF else ""
                title_lbl.configure(text=f"AIRCONTROL · {latest_status.state.value}{lock_tag}")
                mode_tag = "COEXIST" if latest_status.mode == "coexist" else "HANDS-ONLY"
                sub_lbl.configure(
                    text=f"{latest_status.gesture_label}  ·  {mode_tag}",
                    fg=action_accent if latest_status.gesture_label in _ACTION_ACCENTS else "#94A3B8",
                )

            # Update Radial Pie Menu
            latest_radial: Optional[RadialHUDState] = None
            while not self._radial_q.empty():
                try:
                    latest_radial = self._radial_q.get_nowait()
                except queue.Empty:
                    break
            if latest_radial is not None:
                if latest_radial.visible:
                    half = self.RADIAL_SIZE // 2
                    px = max(10, min(screen_w - self.RADIAL_SIZE - 10, latest_radial.center_x - half))
                    py = max(10, min(screen_h - self.RADIAL_SIZE - 10, latest_radial.center_y - half))
                    radial.geometry(f"{self.RADIAL_SIZE}x{self.RADIAL_SIZE}+{px}+{py}")
                    self._draw_radial(radial_canvas, latest_radial)
                    if not radial_shown:
                        radial.deiconify()
                        _make_click_through(radial)
                        radial_shown = True
                elif radial_shown:
                    radial.withdraw()
                    radial_shown = False

            # Update Cursor Ripple FX
            while not self._ripple_q.empty():
                try:
                    active_ripple = self._ripple_q.get_nowait()
                    ripple_frame = 0
                except queue.Empty:
                    break
            if active_ripple is not None:
                if ripple_frame >= ripple_total:
                    active_ripple = None
                    if ripple_shown:
                        ripple.withdraw()
                        ripple_shown = False
                else:
                    half = self.RIPPLE_SIZE // 2
                    ripple.geometry(
                        f"{self.RIPPLE_SIZE}x{self.RIPPLE_SIZE}+{active_ripple.x - half}+{active_ripple.y - half}"
                    )
                    ripple_canvas.delete("all")
                    t = (ripple_frame + 1) / ripple_total
                    r = int(10 + t * 28)
                    lw = max(1, int(4 * (1.0 - t * 0.7)))
                    ripple_canvas.create_oval(
                        half - r, half - r, half + r, half + r, outline=active_ripple.color, width=lw
                    )
                    if active_ripple.label:
                        ripple_canvas.create_text(
                            half,
                            half - r - 8,
                            text=active_ripple.label,
                            fill=active_ripple.color,
                            font=("Segoe UI", 8, "bold"),
                        )
                    if not ripple_shown:
                        ripple.deiconify()
                        _make_click_through(ripple)
                        ripple_shown = True
                    ripple_frame += 1

            root.after(22, poll)

        root.after(22, poll)
        root.mainloop()
