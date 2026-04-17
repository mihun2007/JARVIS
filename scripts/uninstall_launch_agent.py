"""Uninstall the JARVIS macOS LaunchAgent."""

from __future__ import annotations

from launch_agent import PLIST_PATH, unload_if_loaded


def main() -> None:
    unload_if_loaded()
    if PLIST_PATH.exists():
        PLIST_PATH.unlink()
        print(f"Removed JARVIS LaunchAgent: {PLIST_PATH}")
    else:
        print("JARVIS LaunchAgent was not installed.")


if __name__ == "__main__":
    main()
