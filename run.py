"""AirControl entry point."""

from __future__ import annotations

import argparse
import sys

from src.config import Config
from src.daemon import AirControlDaemon
from src.owner_auth import OwnerAuthenticator, run_enrollment


def main() -> int:
    parser = argparse.ArgumentParser(description="AirControl — Owner-locked Windows gesture controller")
    parser.add_argument("--enroll", action="store_true", help="Run 5-second local owner face enrollment")
    parser.add_argument("--preview", action="store_true", help="Show debug camera preview window")
    parser.add_argument("--no-owner-lock", action="store_true", help="Disable owner face lock (testing only)")
    parser.add_argument("--hands-only", action="store_true", help="Start in AirControl-Only mode")
    args = parser.parse_args()

    config = Config.load()
    if args.preview:
        config.show_debug_preview = True
    if args.no_owner_lock:
        config.owner_lock_enabled = False
    if args.hands_only:
        config.mode = "hands_only"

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
