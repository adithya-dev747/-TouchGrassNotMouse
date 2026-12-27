"""Configuration loader and persistence for AirControl."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT_DIR / "config.json"
DEFAULT_OWNER_PROFILE_PATH = ROOT_DIR / "data" / "owner_profile.npz"


@dataclass
class Config:
    camera_index: int = 0
    camera_width: int = 640
    camera_height: int = 480
    active_fps: int = 60
    sleeping_fps: int = 8

    mode: str = "coexist"
    cursor_mode: str = "relative"

    owner_lock_enabled: bool = True
    owner_verify_interval_sec: float = 2.0
    owner_similarity_threshold: float = 0.78
    owner_absent_lock_sec: float = 3.0
    owner_hand_bind_margin: float = 0.55
    owner_liveness_required: bool = True
    gesture_pin_enabled: bool = True
    unlock_pin_sequence: List[str] = field(default_factory=lambda: ["THUMBS_UP", "PEACE"])
    unlock_pin_hold_sec: float = 0.35
    unlock_pin_timeout_sec: float = 4.5

    hardware_override_sleep_sec: float = 2.0
    idle_pause_sec: float = 2.5

    one_euro_min_cutoff: float = 1.5
    one_euro_beta: float = 0.35
    one_euro_d_cutoff: float = 1.0
    move_deadzone: float = 0.0008
    relative_sensitivity: float = 3800.0
    relative_accel_power: float = 1.30
    absolute_box_margin: float = 0.14

    pinch_press_threshold: float = 0.32
    pinch_release_threshold: float = 0.44
    pinch_freeze_ms: int = 110
    drag_hold_sec: float = 0.35
    right_click_hold_sec: float = 0.16
    right_click_cooldown_sec: float = 0.50
    scroll_deadzone: float = 0.0035
    scroll_sensitivity: float = 4200.0

    wake_hold_sec: float = 0.45
    pause_hold_sec: float = 0.60

    show_hud: bool = True
    show_debug_preview: bool = False
    hotkey: str = "<ctrl>+<alt>+a"

    @classmethod
    def load(cls, path: Path = DEFAULT_CONFIG_PATH) -> "Config":
        if not path.exists():
            cfg = cls()
            cfg.save(path)
            return cfg
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        valid_fields = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**valid_fields)

    def save(self, path: Path = DEFAULT_CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)
