"""Local system information and safe system tools."""

from __future__ import annotations

import platform
import subprocess
from typing import Optional

from tools.result import ToolResult


class SystemTools:
    """Small, safe system utilities."""

    def status(self) -> str:
        return "\n".join(
            [
                "JARVIS local status:",
                f"- OS: {platform.system()} {platform.release()}",
                f"- Python: {platform.python_version()}",
                "- OpenAI: not connected",
                "- Voice: disabled",
            ]
        )

    def adjust_volume(self, action: str, value: Optional[int] = None) -> ToolResult:
        """Adjust macOS output volume with AppleScript."""
        if platform.system() != "Darwin":
            return ToolResult(
                False,
                "Volume control is currently implemented for macOS only.",
                {"platform": platform.system()},
            )

        normalized = action.strip().lower()
        if normalized == "up":
            script = self._volume_delta_script(abs(value or 10))
            message = "Raised the volume."
        elif normalized == "down":
            script = self._volume_delta_script(-abs(value or 10))
            message = "Lowered the volume."
        elif normalized == "mute":
            script = "set volume with output muted"
            message = "Muted the volume."
        elif normalized == "unmute":
            script = "set volume without output muted"
            message = "Unmuted the volume."
        elif normalized == "set" and value is not None:
            level = max(0, min(100, int(value)))
            script = f"set volume output volume {level} without output muted"
            message = f"Set the volume to {level}%."
        else:
            return ToolResult(
                False,
                "I can raise, lower, mute, unmute, or set the volume.",
                {"action": action, "value": value},
            )

        return self._run_osascript(script, message, "volume")

    def adjust_brightness(self, action: str, value: Optional[int] = None) -> ToolResult:
        """Adjust macOS display brightness by simulating brightness keys."""
        if platform.system() != "Darwin":
            return ToolResult(
                False,
                "Brightness control is currently implemented for macOS only.",
                {"platform": platform.system()},
            )

        normalized = action.strip().lower()
        if normalized not in {"up", "down"}:
            return ToolResult(
                False,
                "I can raise or lower the screen brightness.",
                {"action": action, "value": value},
            )

        steps = max(1, min(10, int(value or 2)))
        key_code = 144 if normalized == "up" else 145
        script = "\n".join(
            [
                'tell application "System Events"',
                *[f"key code {key_code}" for _ in range(steps)],
                "end tell",
            ]
        )
        message = "Raised the brightness." if normalized == "up" else "Lowered the brightness."
        result = self._run_osascript(script, message, "brightness")
        if not result.success:
            return ToolResult(
                False,
                (
                    "I could not change brightness. macOS may need Accessibility "
                    "permission for Terminal, Python, or your IDE."
                ),
                result.details,
            )
        return result

    def _volume_delta_script(self, delta: int) -> str:
        return "\n".join(
            [
                "set currentVolume to output volume of (get volume settings)",
                f"set targetVolume to currentVolume + ({delta})",
                "if targetVolume > 100 then set targetVolume to 100",
                "if targetVolume < 0 then set targetVolume to 0",
                "set volume output volume targetVolume without output muted",
            ]
        )

    def _run_osascript(self, script: str, success_message: str, control: str) -> ToolResult:
        try:
            completed = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(False, f"Changing {control} took too long.", {"control": control})
        except OSError as exc:
            return ToolResult(
                False,
                f"I could not ask macOS to change {control}: {exc}",
                {"control": control},
            )

        if completed.returncode != 0:
            error = completed.stderr.strip() or completed.stdout.strip()
            return ToolResult(
                False,
                f"I could not change {control}.",
                {"control": control, "error": error},
            )

        return ToolResult(True, success_message, {"control": control})
