# AirControl — Features, Gestures & Implementation Plan

> **Owner-locked, zero-mess, native Windows hand-gesture controller.**  
> Built to coexist effortlessly with your trackpad/mouse—or run completely hands-free—without accidental triggers or bystander hijacking.

---

## 1. What We Are Implementing (v1 Scope)

### A. Owner-Only Access Lock (100% Local & Private)
Only **you** can control your laptop via gestures. Bystanders, friends, or people walking behind you are ignored.
- **5-Second Face Enrollment:** Captures your local face embedding (saved locally in `data/owner_profile.npz`; no cloud, no raw photos stored).
- **Periodic Face Verification + Liveness:** Verifies your identity on wake (with simple anti-photo motion/blink liveness) and re-checks every 1–2 seconds in the background to keep CPU usage low.
- **Spatial Hand-to-Owner Binding:** Even if someone stands behind you or sits next to you while your face is in frame, AirControl only tracks the hand spatially anchored to **your** face/torso bounding region and foreground depth.
- **Secret 2-Step Finger Unlock PIN (Works Alongside Face Lock):** If room lighting changes or you're wearing glasses, show your secret 2-step finger sequence (**`THUMBS_UP` → `PEACE`**, customizable in `config.json`) while `LOCKED` to unlock and turn AirControl straight ON while binding your current face box for bystander protection.
- **Auto-Lock on Step-Away:** If your face leaves the frame for >3 seconds, AirControl immediately enters `LOCKED` state.

### B. Anti-Messiness Signal Engine (No Accidental Triggers)
Designed specifically so small hand movements, tremors, or resting hands **never** cause unintended clicks or cursor jumps:
- **One Euro (1€) Adaptive Filter:** Heavily smooths slow movements for pixel-accurate clicking while keeping fast movements snappy and low-latency.
- **Movement Deadzone:** Ignores micro-jitter below a configurable threshold.
- **Strict Move vs. Act Separation:** Cursor movement *only* happens in the deliberate **Pointer Pose** (index finger extended, other fingers curled). Relaxed/open hands do not move the cursor.
- **Cursor-Freeze-on-Pinch:** The instant a pinch begins, the cursor freezes briefly (~120 ms) so natural finger pull doesn't drag the cursor off the button.
- **Hysteresis & Cooldowns:** Separate press (`0.038`) and release (`0.056`) thresholds prevent double-click flicker; discrete actions enforce hold timers and cooldowns.

### C. 2-Layer State Machine & Smart Coexistence
No clunky manual toggling between mouse and gestures:
```
[OFF (Camera Closed)]      <-- Global Hotkey (Ctrl+Alt+A) or Tray Menu (Privacy & Battery)
         │
         ▼
[LOCKED]                   <-- Waiting for Owner Face Verification
         │
         ▼ (Owner Verified)
[SLEEPING (Low FPS)]       <-- Auto-sleeps when Mouse/Keyboard is touched (Coexist Mode)
         │
         ▼ (Wake Pose 0.5s)
[ACTIVE (30 FPS)]          <-- Tracking gestures; auto-sleeps on idle or Pause Pose
```

- **Coexist Mode (Default):** Hardware input (mouse, trackpad, keyboard) **always wins immediately**. The moment you touch the trackpad or type, AirControl silently sleeps so it never fights your cursor.
- **AirControl-Only Mode (Hands-Free Lock):** Locks into hands-only control with an instant **Pause/Rest gesture** so you can lower your arm safely.

### D. Ergonomic Cursor Modes (Anti-Gorilla Arm)
- **Desk-Anchored Relative Mode (Default):** Rest your elbow/wrist on the desk and move your index finger like an invisible trackpad (relative delta + gentle acceleration curve). No arm fatigue.
- **Absolute Screen Mode (Optional):** Maps an inner calibrated camera box directly to your screen coordinates. Switchable anytime from the system tray.

### E. Native Windows System Integration
- **OS-Level Input Injection:** Uses Windows native `SendInput` (via `ctypes`), so AirControl works across **every** Windows app (Chrome, VS Code, Explorer, PowerPoint, Spotify, etc.)—not trapped in a browser.
- **System Tray App:** Lightweight tray icon with quick controls:
  - Toggle Camera ON/OFF (`Ctrl+Alt+A`)
  - Switch Mode: `Coexist` / `AirControl-Only`
  - Switch Cursor Style: `Desk-Anchored (Relative)` / `Absolute`
  - Show/Hide Status HUD & Debug Camera Preview
  - Re-Enroll Owner Face / Quit
- **Minimal Translucent HUD Pill:** Small, click-through corner overlay showing current state (`OFF`, `LOCKED`, `SLEEPING`, `ACTIVE`, `PAUSED`), active gesture, and owner lock indicator.

---

## 2. Gestures Included (6 Clean, Non-Overlapping Gestures)

Every gesture is chosen so poses cannot be confused with each other or triggered by casual hand motion:

| # | Gesture | Hand Pose | Trigger Rule & Anti-Mess Guard | Action |
| :- | :--- | :--- | :--- | :--- |
| 1 | **Wake / Resume** | **Open Palm** (all 5 fingers extended, facing camera) | Hold steady for **0.5s** inside owner zone | Switches `SLEEPING / PAUSED` → `ACTIVE` |
| 2 | **Pause / Rest** | **Closed Fist** (or lower hand out of frame) | Hold steady for **0.6s** (or 2.0s hand absent) | Switches `ACTIVE` → `PAUSED` (safe to rest arm) |
| 3 | **Move Cursor** | **Index Finger Up** (middle, ring, pinky curled) | Deadzone + 1€ Filter; active only in Pointer Pose | Moves cursor (Relative trackpad or Absolute) |
| 4 | **Left Click / Drag** | **Index + Thumb Pinch** | Hysteresis press/release + **120 ms cursor freeze**; quick pinch (<0.35s) = click, hold (>0.35s) = drag | Left Click / Click-and-Drag |
| 5 | **Right Click** | **Three Fingers Up** (Index + Middle + Ring extended, pinky curled) | 3D joint-angle check + **0.16s hold** + **500 ms cooldown** (zero conflict with Pointer) | Right Click (Context Menu) |
| 6 | **Smooth Scroll** | **Two Fingers Up** (Index + Middle extended, ring/pinky curled) | Anchor-joystick vertical displacement past deadzone; smooth 30-unit wheel ticks | Scroll Up / Down |
| 7 | **App-Aware Radial Pie Menu** | **Rock / Horns (`🤘`)** (Index + Pinky extended, middle/ring curled) | Opens translucent 8-slice wheel around cursor; nudge toward slice & release (center = cancel). Auto-adapts to **YouTube**, **Media**, **Browser**, **Slides**, and **General Windows** | Copy/Paste, Vol±, Mute, Play/Pause, Tabs, Back/Fwd, Voice Typing (`Win+H`) |
| 8 | **Smooth Pinch-to-Zoom** | **Two-Hand Pinch** (pinch thumb+index on both hands, spread apart / bring together) | 100% zero-conflict with 1-hand gestures; sends smooth `Ctrl + Mouse Wheel` ticks + glowing zoom ripple | Universal Zoom In / Zoom Out (Chrome, YouTube, PDFs, VS Code, Photos, Figma) |

> **v2.0 Polish Included:** Dark-mode **Live Settings & Tuning** window (Tray → *Settings & Live Tuning...*), **Glowing Click & Zoom Cursor Ripples**, **Start with Windows** toggle, and **Silent No-Terminal Launcher** (`Launch_AirControl.vbs`).

> **Global Master Kill-Switch (Keyboard):** `Ctrl + Alt + A` immediately turns the camera completely OFF (or back ON) for privacy and battery savings.

---

## 3. What We Intentionally Excluded from v1

To keep AirControl fast, reliable, and clutter-free, the following are **not** included in v1 (may be added in later phases):
- Heavy React/web browser UI required to run the tracker
- 20+ complex finger poses that are hard to remember and prone to false positives
- Eye tracking / Tobii hardware integrations
- Gesture marketplace, team libraries, WebRTC remote control, or cloud analytics
- Custom ML training studio UI (v1 focuses on rock-solid physics, owner-lock, and ergonomics first)

---

## 4. Project Structure

```text
AirControl/
├── FEATURES.md              # This file (scope, features, gestures, architecture)
├── README.md                # Setup, enrollment, and usage instructions
├── requirements.txt         # Python dependencies
├── config.json              # User-tunable thresholds, sensitivity, mode defaults
├── run.py                   # Entry point (starts daemon, tray icon, and HUD)
├── data/
│   └── owner_profile.npz    # Local owner face embedding (generated on enrollment)
└── src/
    ├── __init__.py
    ├── config.py            # Config loader & defaults
    ├── filters.py           # One Euro (1€) filter + deadzone + acceleration curve
    ├── owner_auth.py        # Local face enrollment, verification, liveness & hand binding
    ├── gestures.py          # Pose classifier, hysteresis, pinch-freeze, hold timers
    ├── win_input.py         # Native Windows SendInput + mouse/keyboard activity hook
    ├── state_machine.py     # OFF / LOCKED / SLEEPING / ACTIVE / PAUSED controller
    ├── hud.py               # Translucent click-through status pill overlay
    ├── tray.py              # System tray menu + Ctrl+Alt+A global hotkey
    └── daemon.py            # Main camera & MediaPipe processing loop
```

---

## 5. Future Roadmap (After v1 Is Rock-Solid)

- **v1.1 — App-Specific Profiles:** Auto-switch gesture mappings for PowerPoint (slides + laser), YouTube/Spotify (volume + seek), and VS Code.
- **v1.2 — Radial Pie Menu HUD:** Hold a clutch gesture to open an 8-slice quick-action wheel (Copy, Paste, Mute, Screenshot, `Win+H` Voice Typing).
- **v1.3 — Few-Shot Custom Gestures:** Record 5–10 samples of your own pose/motion and map it to any shortcut locally.
