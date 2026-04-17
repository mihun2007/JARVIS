"""Environment-driven configuration for JARVIS."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv


load_dotenv()


def _get_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    app_name: str = "JARVIS"
    user_name: str = "Mihail"
    language: str = "ro"
    environment: str = "local"
    data_dir: Path = Path("data")
    app_registry_path: Path = Path("config/apps.json")
    site_registry_path: Path = Path("config/sites.json")
    workflow_registry_path: Path = Path("config/workflows.json")
    permission_policy_path: Path = Path("config/permissions.json")
    log_level: str = "INFO"
    ui_mode: str = "web"
    ui_host: str = "127.0.0.1"
    ui_port: int = 8765
    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-5.4"
    realtime_model: str = "gpt-realtime"
    realtime_voice: str = "echo"
    realtime_enabled: bool = True
    use_openai: bool = True
    screen_enabled: bool = True
    screen_capture_dir: Path = Path("data/screenshots")
    screen_image_detail: str = "original"
    screen_model: str = "gpt-5.4"
    screen_reasoning_effort: str = "xhigh"
    screen_max_output_tokens: int = 1200
    voice_enabled: bool = False
    voice_transcription_model: str = "gpt-4o-mini-transcribe"
    voice_sample_rate: int = 16000
    voice_channels: int = 1
    voice_record_seconds: int = 5
    tts_provider: str = "auto"
    tts_voice: str = "Daniel"
    tts_rate: int = 185
    openai_tts_model: str = "gpt-4o-mini-tts"
    openai_tts_voice: str = "echo"
    openai_tts_instructions: str = (
        "Vorbește natural, cald și concis în limba română, ca un asistent personal calm."
    )
    wake_enabled: bool = False
    wake_command_seconds: int = 6
    wake_clap_threshold: float = 0.12
    wake_min_clap_gap_ms: int = 150
    wake_max_clap_gap_ms: int = 1300

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            app_name=os.getenv("JARVIS_APP_NAME", "JARVIS"),
            user_name=os.getenv("JARVIS_USER_NAME", "Mihail"),
            language=os.getenv("JARVIS_LANGUAGE", "ro"),
            environment=os.getenv("JARVIS_ENV", "local"),
            data_dir=Path(os.getenv("JARVIS_DATA_DIR", "data")),
            app_registry_path=Path(
                os.getenv("JARVIS_APP_REGISTRY", "config/apps.json")
            ),
            site_registry_path=Path(
                os.getenv("JARVIS_SITE_REGISTRY", "config/sites.json")
            ),
            workflow_registry_path=Path(
                os.getenv("JARVIS_WORKFLOW_REGISTRY", "config/workflows.json")
            ),
            permission_policy_path=Path(
                os.getenv("JARVIS_PERMISSION_POLICY", "config/permissions.json")
            ),
            log_level=os.getenv("JARVIS_LOG_LEVEL", "INFO"),
            ui_mode=os.getenv("JARVIS_UI_MODE", "web"),
            ui_host=os.getenv("JARVIS_UI_HOST", "127.0.0.1"),
            ui_port=_get_int("JARVIS_UI_PORT", 8765),
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-5.4"),
            realtime_model=os.getenv("OPENAI_REALTIME_MODEL", "gpt-realtime"),
            realtime_voice=os.getenv("OPENAI_REALTIME_VOICE", "echo"),
            realtime_enabled=_get_bool("JARVIS_REALTIME_ENABLED", True),
            use_openai=_get_bool("JARVIS_USE_OPENAI", True),
            screen_enabled=_get_bool("JARVIS_SCREEN_ENABLED", True),
            screen_capture_dir=Path(
                os.getenv("JARVIS_SCREEN_CAPTURE_DIR", "data/screenshots")
            ),
            screen_image_detail=os.getenv("JARVIS_SCREEN_IMAGE_DETAIL", "original"),
            screen_model=os.getenv("JARVIS_SCREEN_MODEL", "gpt-5.4"),
            screen_reasoning_effort=os.getenv("JARVIS_SCREEN_REASONING_EFFORT", "xhigh"),
            screen_max_output_tokens=_get_int("JARVIS_SCREEN_MAX_OUTPUT_TOKENS", 1200),
            voice_enabled=_get_bool("JARVIS_VOICE_ENABLED", False),
            voice_transcription_model=os.getenv(
                "JARVIS_VOICE_TRANSCRIPTION_MODEL",
                "gpt-4o-mini-transcribe",
            ),
            voice_sample_rate=_get_int("JARVIS_VOICE_SAMPLE_RATE", 16000),
            voice_channels=_get_int("JARVIS_VOICE_CHANNELS", 1),
            voice_record_seconds=_get_int("JARVIS_VOICE_RECORD_SECONDS", 5),
            tts_provider=os.getenv("JARVIS_TTS_PROVIDER", "auto"),
            tts_voice=os.getenv("JARVIS_TTS_VOICE", "Daniel"),
            tts_rate=_get_int("JARVIS_TTS_RATE", 185),
            openai_tts_model=os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
            openai_tts_voice=os.getenv(
                "OPENAI_TTS_VOICE",
                os.getenv("OPENAI_REALTIME_VOICE", "echo"),
            ),
            openai_tts_instructions=os.getenv(
                "OPENAI_TTS_INSTRUCTIONS",
                "Vorbește natural, cald și concis în limba română, ca un asistent personal calm.",
            ),
            wake_enabled=_get_bool("JARVIS_WAKE_ENABLED", False),
            wake_command_seconds=_get_int("JARVIS_WAKE_COMMAND_SECONDS", 6),
            wake_clap_threshold=_get_float("JARVIS_WAKE_CLAP_THRESHOLD", 0.12),
            wake_min_clap_gap_ms=_get_int("JARVIS_WAKE_MIN_CLAP_GAP_MS", 150),
            wake_max_clap_gap_ms=_get_int("JARVIS_WAKE_MAX_CLAP_GAP_MS", 1300),
        )


settings = Settings.from_env()
