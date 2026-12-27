"""AirControl entry point."""

from __future__ import annotations

import argparse
import ctypes
import sys

from src.config import Config
from src.daemon import AirControlDaemon
from src.owner_auth import OwnerAuthenticator, run_enrollment

ERROR_ALREADY_EXISTS = 183


def _acquire_single_instance_mutex():
    """Ensure only ONE AirControl process runs at a time so the webcam is never contested."""
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\AirControl_SingleInstance_Mutex")
    if ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return None
    return handle


def main() -> int:
    parser = argparse.ArgumentParser(description="AirControl — Owner-locked Windows gesture controller")
    parser.add_argument("--enroll", action="store_true", help="Run 5-second local owner face enrollment")
    parser.add_argument("--preview", action="store_true", help="Show debug camera preview window")
    parser.add_argument("--no-owner-lock", action="store_true", help="Disable owner face lock (testing only)")
    parser.add_argument("--hands-only", action="store_true", help="Start in AirControl-Only mode")
    parser.add_argument("--media", action="store_true", help="Start in Lean-Back Media & Slides mode")
    args = parser.parse_args()

    mutex = _acquire_single_instance_mutex()
    if mutex is None:
        print("[AirControl] Another AirControl instance is already running. Exiting cleanly.")
        return 0

    config = Config.load()
    if args.preview:
        config.show_debug_preview = True
    if args.no_owner_lock:
        config.owner_lock_enabled = False
    if args.hands_only:
        config.mode = "hands_only"
    if args.media:
        config.control_profile = "media_slides"

    if args.enroll:
        ok = run_enrollment(config)
        return 0 if ok else 1

    # Prompt first-time enrollment if owner lock is enabled and no profile exists yet
    if config.owner_lock_enabled:
        auth = OwnerAuthenticator(config)
        if not auth.is_enrolled:
            print("[AirControl] No owner profile found. Starting first-time 5-second enrollment...")
            if not run_enrollment(config):
                print("[AirControl] Enrollment cancelled. Exiting.")
                return 1

    print("[AirControl] Running in background. Look for the tray icon & top-right status pill.")
    print(f"[AirControl] Master camera kill-switch: {config.hotkey}")
    daemon = AirControlDaemon(config)
    daemon.start()
    return 0


if __name__ == "__main__":
    sys.exit(main())
