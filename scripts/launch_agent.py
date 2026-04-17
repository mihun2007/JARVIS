"""Shared helpers for JARVIS macOS LaunchAgent scripts."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict


LABEL = "com.mihail.jarvis"
SOURCE_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOT = Path.home() / ".jarvis-assistant-runtime"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
RUNNER_PATH = RUNTIME_ROOT / "data" / "launchd" / "run_jarvis_background.sh"


def python_executable(root: Path = RUNTIME_ROOT) -> str:
    """Use the project virtualenv when available."""
    python_path = root / ".venv" / "bin" / "python"
    if python_path.exists():
        return str(python_path)
    return sys.executable


def sync_runtime() -> Path:
    """Copy the project to a launchd-friendly runtime folder.

    macOS privacy controls often block background LaunchAgents from reading
    projects stored in Documents/Desktop/Downloads. A local runtime copy under
    the home folder keeps startup reliable without changing the working copy.
    """
    ignored_names = {
        ".git",
        ".venv",
        ".pytest_cache",
        "__pycache__",
        "jarvis.out.log",
        "jarvis.err.log",
    }

    def ignore(_directory: str, names: list[str]) -> set[str]:
        ignored = {name for name in names if name in ignored_names}
        ignored.update({name for name in names if name.endswith(".pyc")})
        return ignored

    RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)
    runtime_venv = RUNTIME_ROOT / ".venv"
    if runtime_venv.is_symlink():
        runtime_venv.unlink()
    shutil.copytree(
        SOURCE_ROOT,
        RUNTIME_ROOT,
        dirs_exist_ok=True,
        ignore=ignore,
        symlinks=True,
    )
    source_venv = SOURCE_ROOT / ".venv"
    if source_venv.exists() and not runtime_venv.exists():
        runtime_venv.symlink_to(source_venv, target_is_directory=True)
    return RUNTIME_ROOT


def launch_agent_payload() -> Dict[str, object]:
    """Build a macOS LaunchAgent plist payload."""
    logs_dir = RUNTIME_ROOT / "data" / "launchd"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return {
        "Label": LABEL,
        "ProgramArguments": [
            "/bin/zsh",
            str(RUNNER_PATH),
        ],
        "WorkingDirectory": str(RUNTIME_ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(logs_dir / "jarvis.out.log"),
        "StandardErrorPath": str(logs_dir / "jarvis.err.log"),
        "EnvironmentVariables": {
            "PYTHONUNBUFFERED": "1",
            "JARVIS_UI_MODE": "web",
            "JARVIS_VOICE_ENABLED": "true",
            "JARVIS_WAKE_ENABLED": "true",
        },
    }


def write_runner(path: Path = RUNNER_PATH) -> Path:
    """Write a small shell runner used by launchd."""
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(
        [
            "#!/bin/zsh",
            "set -e",
            f"cd {str(RUNTIME_ROOT)!r}",
            "export PYTHONUNBUFFERED=1",
            "export JARVIS_UI_MODE=web",
            "export JARVIS_VOICE_ENABLED=true",
            "export JARVIS_WAKE_ENABLED=true",
            f"exec {python_executable(RUNTIME_ROOT)!r} {str(RUNTIME_ROOT / 'app' / 'main.py')!r}",
            "",
        ]
    )
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def write_plist(path: Path = PLIST_PATH) -> Path:
    """Write the LaunchAgent plist file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path == PLIST_PATH:
        sync_runtime()
        write_runner(RUNNER_PATH)
    with path.open("wb") as file:
        plistlib.dump(launch_agent_payload(), file, sort_keys=False)
    return path


def launchctl_target() -> str:
    """Return the current user launchctl target."""
    return f"gui/{os.getuid()}"


def run_launchctl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
    """Run launchctl and return the completed process."""
    return subprocess.run(
        ["launchctl", *args],
        capture_output=True,
        check=check,
        text=True,
    )


def unload_if_loaded() -> None:
    """Best-effort unload before reinstalling or removing."""
    run_launchctl("bootout", launchctl_target(), str(PLIST_PATH), check=False)
