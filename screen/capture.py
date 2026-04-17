"""Local macOS screen capture helpers."""

from __future__ import annotations

import platform
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.config import Settings


class ScreenCaptureError(RuntimeError):
    """Raised when the screen cannot be captured."""


@dataclass
class ScreenCapture:
    """Capture the current screen only when explicitly requested."""

    settings: Settings

    def capture(self) -> Path:
        """Capture the current screen to a local PNG file."""
        if not self.settings.screen_enabled:
            raise ScreenCaptureError("Screen analysis is disabled. Set JARVIS_SCREEN_ENABLED=true.")

        if platform.system() != "Darwin":
            raise ScreenCaptureError("Screen capture is currently implemented for macOS only.")

        capture_dir = self.settings.screen_capture_dir
        capture_dir.mkdir(parents=True, exist_ok=True)
        path = capture_dir / f"screen-{datetime.now().strftime('%Y%m%d-%H%M%S')}.png"

        try:
            completed = subprocess.run(
                ["screencapture", "-x", str(path)],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired as exc:
            raise ScreenCaptureError("Capturing the screen took too long.") from exc
        except OSError as exc:
            raise ScreenCaptureError(f"I could not ask macOS to capture the screen: {exc}") from exc

        if completed.returncode != 0 or not path.exists() or path.stat().st_size == 0:
            error = completed.stderr.strip() or completed.stdout.strip()
            hint = (
                "macOS may need Screen Recording permission for Terminal, Python, "
                "or your IDE in System Settings > Privacy & Security > Screen Recording."
            )
            detail = f" {error}" if error else ""
            raise ScreenCaptureError(f"I could not capture the screen.{detail} {hint}")

        return path
