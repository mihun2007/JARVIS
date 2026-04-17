"""Headless background UI for LaunchAgent wake mode."""

from __future__ import annotations

import time

from app.assistant_service import AssistantService, ChatMessage
from voice.background_wake import BackgroundWakeListener
from voice.wake_word import WakeWordDetector


class BackgroundUI:
    """Run JARVIS quietly in the background with clap wake enabled."""

    def __init__(self, service: AssistantService) -> None:
        self.service = service
        self.wake_listener = BackgroundWakeListener(
            service=service,
            detector=WakeWordDetector(service.state.settings),
            on_status=self._append_status,
        )
        self.running = True

    def run(self) -> None:
        print(f"{self.service.state.settings.app_name} background mode online.", flush=True)
        print(f"JARVIS: {self.service.startup_greeting()}", flush=True)
        self.wake_listener.start()
        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            self.wake_listener.stop()
            print("JARVIS: Background mode stopped.", flush=True)

    def _append_status(self, message: str) -> None:
        self.service.history.append(ChatMessage("assistant", message))
        print(f"JARVIS: {message}", flush=True)
