# AirControl

**Owner-locked, zero-mess, native Windows hand-gesture controller.**

See [FEATURES.md](FEATURES.md) for the full list of features, gestures, anti-messiness rules, and architecture.

## Quick Start

1. **Install dependencies:**
   ```powershell
   cd C:\Users\LENOVO\AirControl
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Enroll your face (5-second local owner lock):**
   ```powershell
   python run.py --enroll
   ```
   Look at the camera for a few seconds and blink naturally. Your face signature is saved locally to `data/owner_profile.npz` (never uploaded).

3. **Run AirControl:**
   ```powershell
   python run.py
   ```
   - A tiny status pill appears in the top-right corner (`LOCKED`, `SLEEPING`, `ACTIVE`, `PAUSED`, `OFF`).
   - A system tray icon lets you switch between **Coexist Mode** and **AirControl-Only Mode**, switch **Desk-Anchored Relative** vs **Absolute** cursor, re-enroll your face, or toggle a debug camera preview.
   - Press **`Ctrl + Alt + A`** anytime as a master camera kill-switch (closes the webcam completely).

## Core Gestures (Summary)

### Pointer & Mouse Profile (Default)
| Gesture | Pose | Action |
| :--- | :--- | :--- |
| **Wake / Resume** | Open Palm (hold 0.5s) | Wakes AirControl |
| **Pause / Rest** | Closed Fist (hold 0.6s) or lower hand | Pauses tracking safely |
| **Move Cursor** | Index Finger Up (others curled) | Smooth 120Hz cursor movement |
| **Left Click / Drag** | Index + Thumb Pinch | Quick = Click, Hold = Drag |
| **Right Click** | Three Fingers Up (Index + Middle + Ring) | Right Click |
| **Smooth Scroll** | Index + Middle Up (move vertically) | Anchor-joystick smooth scroll |

### Lean-Back Media & Slides Remote Profile *(Tray → Profile: Media & Slides Remote, or `python run.py --media`)*
| Gesture | Pose | YouTube | PowerPoint / Slides | Spotify / VLC |
| :--- | :--- | :--- | :--- | :--- |
| **Swipe Right** | Fast open-hand flick `→` | Skip **+10s** (`L`) | **Next Slide** (`→`) | **Next Track** |
| **Swipe Left** | Fast open-hand flick `←` | Rewind **−10s** (`J`) | **Prev Slide** (`←`) | **Prev Track** |
| **Open Palm Hold** | Hold steady `0.5s` | **Play / Pause** (`K`) | **Play / Pause** | **Play / Pause** |
| **Two Fingers Up/Down** | `✌️` move up or down | **Volume + / −** | **Volume + / −** | **Volume + / −** |
| **Three Fingers Hold** | Hold `0.35s` | **Fullscreen** (`F`) | **Mute** | **Mute** |
| **Closed Fist** | Hold `0.6s` | Pause safely | Pause safely | Pause safely |

### Easter Egg
- Hold **Two Boxing Fists (`🥊🥊`)** for `0.5s` → Triggers the **7-Stage Iron Man Mark 85 Suit-Up** & J.A.R.V.I.S. Visor HUD!
