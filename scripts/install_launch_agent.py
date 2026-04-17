"""Install JARVIS as a macOS LaunchAgent for background clap wake mode."""

from __future__ import annotations

from launch_agent import (
    PLIST_PATH,
    RUNTIME_ROOT,
    launchctl_target,
    run_launchctl,
    unload_if_loaded,
    write_plist,
)


def main() -> None:
    plist_path = write_plist()
    unload_if_loaded()
    result = run_launchctl("bootstrap", launchctl_target(), str(plist_path), check=False)
    if result.returncode != 0:
        print("Could not start LaunchAgent.")
        print(result.stderr.strip() or result.stdout.strip())
        raise SystemExit(result.returncode)

    run_launchctl("enable", f"{launchctl_target()}/{PLIST_PATH.stem}", check=False)
    print(f"Installed JARVIS LaunchAgent: {plist_path}")
    print(f"Runtime copy: {RUNTIME_ROOT}")
    print("JARVIS will start at login with the browser UI and clap wake mode.")
    print(f"Logs: {RUNTIME_ROOT / 'data' / 'launchd' / 'jarvis.out.log'}")
    print(f"Errors: {RUNTIME_ROOT / 'data' / 'launchd' / 'jarvis.err.log'}")
    print(
        "Run this installer again after changing code or .env so the runtime copy is refreshed."
    )


if __name__ == "__main__":
    main()
