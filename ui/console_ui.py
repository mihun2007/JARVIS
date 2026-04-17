"""Console interface for the local JARVIS prototype."""

from __future__ import annotations

from app.assistant_service import AssistantService
from voice.background_wake import BackgroundWakeListener
from voice.wake_word import WakeWordDetector


class ConsoleUI:
    """Console chat loop for text-first local assistant use."""

    def __init__(self, service: AssistantService) -> None:
        self.service = service
        self.wake_listener = BackgroundWakeListener(
            service=service,
            detector=WakeWordDetector(service.state.settings),
            on_status=lambda message: print(f"\nJARVIS: {message}"),
        )

    def run(self) -> None:
        print(f"{self.service.state.settings.app_name} online.")
        print(f"JARVIS: {self.service.startup_greeting()}")
        print("Mod text pregătit. Scrie '/voice' pentru voce, 'help' pentru exemple sau 'quit' pentru ieșire.")
        self.wake_listener.start()

        while True:
            try:
                user_input = input("\nYou: ")
            except (EOFError, KeyboardInterrupt):
                self.wake_listener.stop()
                print("\nJARVIS: Rămân în așteptare.")
                return

            if user_input.strip().lower() in {"quit", "exit"}:
                self.wake_listener.stop()
                print("JARVIS: Rămân în așteptare.")
                return

            if user_input.strip().lower() in {"/voice", "voice", "v"}:
                self._run_voice_turn()
                continue

            turn = self.service.send_text(user_input)
            print(f"\n{turn.result.render()}")

    def _run_voice_turn(self) -> None:
        if not self.service.state.settings.voice_enabled:
            print("JARVIS: Modul vocal este oprit. Setează JARVIS_VOICE_ENABLED=true ca să îl activezi.")
            return

        try:
            turn = self.service.listen_once()
        except Exception as exc:
            print(f"JARVIS: {self.service.describe_voice_failure(exc)}")
            print("JARVIS: Modul text rămâne disponibil.")
            return

        print(f"You said: {turn.user_text}")
        print(f"\n{turn.result.render()}")

        try:
            self.service.speak_last()
        except Exception as exc:
            print(f"JARVIS: {self.service.describe_voice_failure(exc)}")
