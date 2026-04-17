"""Background wake loop for clap-activated voice turns."""

from __future__ import annotations

import logging
import platform
import threading
from pathlib import Path
from typing import Callable, Optional

from app.assistant_service import AssistantService
from voice.wake_word import WakeWordDetector


class BackgroundWakeListener:
    """Run clap detection in a background thread while JARVIS is open."""

    def __init__(
        self,
        service: AssistantService,
        detector: WakeWordDetector,
        on_status: Optional[Callable[[str], None]] = None,
        on_wake: Optional[Callable[[], None]] = None,
    ) -> None:
        self.service = service
        self.detector = detector
        self.on_status = on_status or (lambda message: None)
        self.on_wake = on_wake
        self.logger = logging.getLogger(__name__)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._wake_lock_path = Path.home() / ".jarvis-assistant-wake.lock"
        self._ack_index = 0
        self._acknowledgements = (
            "Te ascult, Mihail.",
            "Da, Mihail. Spune-mi.",
            "Sunt aici. Ce facem?",
            "Am auzit. Te ascult.",
        )

    def start(self) -> None:
        if not self.service.state.settings.wake_enabled:
            return
        if not self.service.state.settings.voice_enabled:
            self.on_status(
                "Wake mode este activat, dar voice mode este oprit. Setează JARVIS_VOICE_ENABLED=true."
            )
            return
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self.on_status("Wake mode activ: bate de două ori din palme ca să mă chemi.")

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.detector.wait_for_wake_word()
                if self._stop.is_set():
                    return
                self._handle_wake()
            except Exception as exc:
                self.logger.warning("wake listener failed: %s", exc)
                self.on_status(f"Wake mode s-a oprit: {exc}")
                return

    def _handle_wake(self) -> None:
        if not self._try_begin_wake_turn():
            self.logger.info("wake turn ignored because another JARVIS process is active")
            return
        try:
            if self.on_wake is not None:
                self.on_wake()
                return
            acknowledgement = self._next_acknowledgement()
            self.on_status(acknowledgement)
            try:
                if self.service.voice is None:
                    raise RuntimeError("Voice mode is not available.")
                self.service.voice.speak(acknowledgement)
                seconds = self.service.state.settings.wake_command_seconds
                turn = self.service.listen_for_seconds(seconds)
                self.on_status(f"Am auzit: {turn.user_text}")
                self.on_status(turn.result.message)
                self.service.speak_last()
            except Exception as exc:
                self.logger.warning("wake voice turn failed: %s", exc)
                self.on_status(self.service.describe_voice_failure(exc))
        finally:
            self._finish_wake_turn()

    def _next_acknowledgement(self) -> str:
        acknowledgement = self._acknowledgements[self._ack_index % len(self._acknowledgements)]
        self._ack_index += 1
        return acknowledgement

    def _try_begin_wake_turn(self) -> bool:
        self._wake_lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._wake_lock_file = self._wake_lock_path.open("w", encoding="utf-8")
        if platform.system() != "Darwin":
            return True

        import fcntl

        try:
            fcntl.flock(self._wake_lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._wake_lock_file.close()
            return False
        return True

    def _finish_wake_turn(self) -> None:
        lock_file = getattr(self, "_wake_lock_file", None)
        if lock_file is None:
            return
        if platform.system() == "Darwin":
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()
        self._wake_lock_file = None
