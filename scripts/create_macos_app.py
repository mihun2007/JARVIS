#!/usr/bin/env python3
"""Create a small macOS app launcher for the local JARVIS service."""

from __future__ import annotations

import plistlib
from pathlib import Path

from launch_agent import LABEL


APP_NAME = "JARVIS"
APP_PATH = Path.home() / "Applications" / f"{APP_NAME}.app"
URL = "http://127.0.0.1:8765"


def main() -> None:
    contents = APP_PATH / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    macos.mkdir(parents=True, exist_ok=True)
    resources.mkdir(parents=True, exist_ok=True)

    executable = macos / APP_NAME
    executable.write_text(_launcher_script(), encoding="utf-8")
    executable.chmod(0o755)

    info = {
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleIdentifier": "com.mihail.jarvis.launcher",
        "CFBundleVersion": "1.0",
        "CFBundleShortVersionString": "1.0",
        "CFBundleExecutable": APP_NAME,
        "CFBundlePackageType": "APPL",
        "LSMinimumSystemVersion": "10.15",
        "LSUIElement": False,
    }
    with (contents / "Info.plist").open("wb") as file:
        plistlib.dump(info, file, sort_keys=False)

    print(f"Created macOS launcher: {APP_PATH}")
    print(f"Open it from Finder or run: open {APP_PATH}")


def _launcher_script() -> str:
    return f"""#!/bin/zsh
set -e

URL={URL!r}
LABEL={LABEL!r}
TARGET="gui/$(id -u)/$LABEL"

if ! /usr/bin/curl -fsS "$URL/api/state" >/dev/null 2>&1; then
  /bin/launchctl kickstart -k "$TARGET" >/dev/null 2>&1 || true
  for attempt in {{1..20}}; do
    if /usr/bin/curl -fsS "$URL/api/state" >/dev/null 2>&1; then
      break
    fi
    /bin/sleep 0.25
  done
fi

/usr/bin/open "$URL"
"""


if __name__ == "__main__":
    main()
