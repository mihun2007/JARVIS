#!/usr/bin/env python3
"""Minimal runnable entrypoint for the JARVIS assistant."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assistant_service import AssistantService
from app.config import settings
from app.state import AppState
from brain.openai_client import OpenAIResponsesClient
from brain.router import CommandRouter
from memory.store import MemoryStore
from screen.analyzer import ScreenAnalyzer
from screen.capture import ScreenCapture
from ui.console_ui import ConsoleUI
from ui.web_ui import WebUI
from voice.audio_recorder import AudioRecorder
from voice.interaction import VoiceInteraction
from voice.speech_to_text import SpeechToText
from voice.text_to_speech import TextToSpeech


def build_service() -> AssistantService:
    """Wire together the local-first assistant backend."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        filename=settings.data_dir / "jarvis.log",
        force=True,
    )

    memory = MemoryStore(settings.data_dir / "memory.sqlite3")
    state = AppState(settings=settings, memory=memory)
    router = CommandRouter(state=state)
    screen_analyzer = ScreenAnalyzer(
        settings=settings,
        capture=ScreenCapture(settings),
        client=OpenAIResponsesClient(settings),
    )
    voice = VoiceInteraction(
        recorder=AudioRecorder(settings),
        speech_to_text=SpeechToText(settings),
        text_to_speech=TextToSpeech(settings),
    )
    return AssistantService(
        router=router,
        state=state,
        voice=voice,
        screen_analyzer=screen_analyzer,
    )


def build_app() -> object:
    """Build the configured user interface."""
    service = build_service()
    ui_mode = settings.ui_mode.strip().lower()
    if ui_mode == "background":
        from ui.background_ui import BackgroundUI

        return BackgroundUI(service=service)
    if ui_mode == "console":
        return ConsoleUI(service=service)
    if ui_mode == "tk":
        from ui.desktop_ui import DesktopUI

        return DesktopUI(service=service)
    return WebUI(service=service)


def main() -> None:
    ui = build_app()
    ui.run()


if __name__ == "__main__":
    main()
