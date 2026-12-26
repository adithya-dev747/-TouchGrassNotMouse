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

| Gesture | Pose | Action |
| :--- | :--- | :--- |
| **Wake / Resume** | Open Palm (hold 0.5s) | Wakes AirControl |
| **Pause / Rest** | Closed Fist (hold 0.6s) or lower hand | Pauses tracking safely |
| **Move Cursor** | Index Finger Up (others curled) | Moves cursor |
| **Left Click / Drag** | Index + Thumb Pinch | Quick = Click, Hold = Drag |
| **Right Click** | Middle + Thumb Pinch (hold 0.2s) | Right Click |
| **Smooth Scroll** | Index + Middle Up (move vertically) | Scroll Up / Down |
