# TouchGrassNotMouse (AirControl v2.0)

**Owner-locked, zero-mess, 120Hz native Windows hand-gesture controller.**

Control Windows without touching your mouse—while your real mouse/trackpad always wins the instant you touch it, and bystanders are completely ignored.

See [FEATURES.md](FEATURES.md) for the full technical architecture, anti-messiness pipeline, and complete feature breakdown.

## Highlights (v2.0)

- **Owner-Only Lock (100% Local & Private):** 5-second local face enrollment + liveness + spatial bystander-hand rejection + **Secret 2-Step Finger Unlock PIN** (`👍` → `✌️`, customizable) when room lighting changes.
- **120Hz Micro-Interpolated Precision Pointer:** Knuckle-anchored tracking (pinching never pulls the cursor off a button) + One Euro adaptive filter + sub-pixel remainder + trackpad velocity curve.
- **3D Bone-Angle Gesture Engine:** Measures actual 3D PIP/DIP joint angles with per-finger Schmitt hysteresis and 5-frame majority voting—zero gesture coexistence.
- **App-Aware GTA-Style Radial Pie Menu (`🤘`):** Hold Rock/Horns to spawn a translucent 8-slice wheel around your cursor that automatically adapts to **YouTube**, **Spotify/VLC**, **Chrome/Edge**, **PowerPoint/Slides**, and **General Windows** (including `Win+H` Voice Typing).
- **Two-Hand Smooth Pinch-to-Zoom:** Pinch both hands and spread apart / bring together for universal `Ctrl + Wheel` zoom.
- **Modern UI & Silent Windows App Feel:** Translucent click-through status HUD, glowing click/zoom cursor ripples, dark-mode **Live Settings & Tuning** window, **Start with Windows** toggle, and a **Silent No-Terminal Launcher** (`Launch_AirControl.vbs`).

## Quick Start

1. **Install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **Launch silently (no terminal window):**
   Double-click **`Launch_AirControl.vbs`** *(or **`Start_AirControl.bat`** if you want the debug camera preview).*
3. **First run only:** Look at the camera for 5 seconds to save your local owner profile (`data/owner_profile.npz`, never uploaded).

## Core Gestures

| Gesture | Pose | Action |
| :--- | :--- | :--- |
| **Secret Unlock PIN** | `👍` (0.35s) → `✌️` (0.35s) | Unlocks from `LOCKED` straight to `ACTIVE` |
| **Wake / Resume** | Open Palm (0.45s) | Wakes AirControl |
| **Move Cursor** | Index Finger Up (1 finger) | Smooth 120Hz cursor movement |
| **Left Click / Drag** | Index + Thumb Pinch | Quick tap = Click, Hold = Drag & Drop |
| **Smooth Scroll** | Index + Middle Up (2 fingers) | Anchor-joystick continuous scroll |
| **Right Click** | Index + Middle + Ring Up (3 fingers) | Right Click (Context Menu) |
| **App-Aware Radial Wheel** | Rock / Horns (`🤘` Index + Pinky) | Flick toward 1 of 8 app-specific shortcuts & release |
| **Pinch-to-Zoom** | Both Hands Pinch + Spread/Contract | Universal Zoom In / Out (`Ctrl + Wheel`) |
| **Pause / Rest** | Closed Fist (0.6s) or lower hand | Pauses safely |
| **Master Camera Kill-Switch** | `Ctrl + Alt + A` | Closes webcam completely (LED off) |
