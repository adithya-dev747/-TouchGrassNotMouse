"""Modern dark-mode Live Settings & Tuning window for AirControl."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Callable, Optional

from .config import Config, ROOT_DIR

_PIN_POSES = ["THUMBS_UP", "PEACE", "THREE", "ROCK", "FIST", "PALM"]
_RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_REG_NAME = "AirControl"


def is_autostart_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, _RUN_REG_NAME)
            return True
    except Exception:
        return False


def set_autostart(enabled: bool) -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                exe = str(pythonw if pythonw.exists() else sys.executable)
                script = str(ROOT_DIR / "run.py")
                winreg.SetValueEx(key, _RUN_REG_NAME, 0, winreg.REG_SZ, f'"{exe}" "{script}"')
            else:
                try:
                    winreg.DeleteValue(key, _RUN_REG_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception as exc:
        print(f"[AirControl] Autostart update failed: {exc}")
        return False


class SettingsWindow:
    """Opens a sleek dark-mode settings panel that live-updates Config without restarting."""

    def __init__(self, config: Config, on_apply: Callable[[], None]) -> None:
        self.config = config
        self.on_apply = on_apply
        self._thread: Optional[threading.Thread] = None
        self._is_open = False

    def open(self) -> None:
        if self._is_open:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self._is_open = True
        try:
            root = tk.Tk()
            root.title("AirControl — Live Settings")
            root.geometry("430x560")
            root.resizable(False, False)
            root.configure(bg="#0F172A")
            root.attributes("-topmost", True)

            style = ttk.Style(root)
            try:
                style.theme_use("clam")
            except Exception:
                pass
            style.configure("TCombobox", fieldbackground="#1E293B", background="#1E293B", foreground="#F8FAFC")

            def heading(text: str) -> None:
                tk.Label(
                    root,
                    text=text,
                    bg="#0F172A",
                    fg="#38BDF8",
                    font=("Segoe UI", 9, "bold"),
                    anchor="w",
                ).pack(fill="x", padx=20, pady=(14, 4))

            def add_slider(label: str, from_: float, to: float, res: float, initial: float, cb: Callable[[float], None]):
                row = tk.Frame(root, bg="#0F172A")
                row.pack(fill="x", padx=20, pady=3)
                val_var = tk.StringVar(value=f"{initial:.2f}" if res < 1 else f"{int(initial)}")
                tk.Label(row, text=label, bg="#0F172A", fg="#E2E8F0", font=("Segoe UI", 9)).pack(side="left")
                tk.Label(row, textvariable=val_var, bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 9, "bold")).pack(side="right")

                def _on_move(v: str) -> None:
                    fv = float(v)
                    val_var.set(f"{fv:.2f}" if res < 1 else f"{int(fv)}")
                    cb(fv)
                    self.on_apply()

                s = tk.Scale(
                    root,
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
                root,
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

            pin_row = tk.Frame(root, bg="#0F172A")
            pin_row.pack(fill="x", padx=20, pady=6)
            tk.Label(pin_row, text="Secret Unlock PIN:", bg="#0F172A", fg="#E2E8F0", font=("Segoe UI", 9)).pack(side="left")

            seq = self.config.unlock_pin_sequence if len(self.config.unlock_pin_sequence) >= 2 else ["THUMBS_UP", "PEACE"]
            pin1 = tk.StringVar(value=seq[0])
            pin2 = tk.StringVar(value=seq[1])

            def _update_pin(_=None) -> None:
                self.config.unlock_pin_sequence = [pin1.get(), pin2.get()]
                self.on_apply()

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
                root,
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

            status_lbl = tk.Label(root, text="Changes apply live immediately.", bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 8))
            status_lbl.pack(fill="x", padx=20, pady=(12, 4))

            def _save() -> None:
                self.config.save()
                status_lbl.configure(text="Saved to config.json!", fg="#34D399")

            btn_row = tk.Frame(root, bg="#0F172A")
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
                command=root.destroy,
                bg="#1E293B",
                fg="#E2E8F0",
                activebackground="#334155",
                activeforeground="#FFFFFF",
                relief="flat",
                font=("Segoe UI", 9),
                padx=14,
                pady=6,
            ).pack(side="right")

            root.mainloop()
        finally:
            self._is_open = False
