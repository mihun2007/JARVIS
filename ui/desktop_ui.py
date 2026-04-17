"""Tkinter desktop interface for JARVIS."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import scrolledtext
from typing import Callable

from app.assistant_service import AssistantService, AssistantTurn
from voice.background_wake import BackgroundWakeListener
from voice.wake_word import WakeWordDetector


class DesktopUI:
    """Minimal local desktop UI with clear assistant state."""

    def __init__(self, service: AssistantService) -> None:
        self.service = service
        self.events: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.wake_listener = BackgroundWakeListener(
            service=service,
            detector=WakeWordDetector(service.state.settings),
            on_status=lambda message: self.events.put(lambda: self._append("assistant", message)),
        )
        self.root = tk.Tk()
        self.root.title("JARVIS Assistant")
        self.root.geometry("860x620")
        self.root.minsize(720, 520)
        self.root.configure(bg="#071014")

        self.state_var = tk.StringVar(value="READY")
        self.last_action_var = tk.StringVar(value="Last action: none")
        self.input_var = tk.StringVar()

        self._build()
        self._set_state("READY")
        self._append("assistant", self.service.startup_greeting())
        self.wake_listener.start()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.after(100, self._drain_events)

    def run(self) -> None:
        self.root.mainloop()

    def _close(self) -> None:
        self.wake_listener.stop()
        self.root.destroy()

    def _build(self) -> None:
        shell = tk.Frame(self.root, bg="#071014", padx=22, pady=18)
        shell.pack(fill=tk.BOTH, expand=True)

        header = tk.Frame(shell, bg="#071014")
        header.pack(fill=tk.X)

        title = tk.Label(
            header,
            text="JARVIS",
            bg="#071014",
            fg="#d8fbff",
            font=("Helvetica", 24, "bold"),
        )
        title.pack(side=tk.LEFT)

        subtitle = tk.Label(
            header,
            text="local desktop assistant",
            bg="#071014",
            fg="#6fb8c4",
            font=("Helvetica", 12),
        )
        subtitle.pack(side=tk.LEFT, padx=(12, 0), pady=(8, 0))

        state = tk.Label(
            header,
            textvariable=self.state_var,
            bg="#0e2a33",
            fg="#9af7ff",
            padx=12,
            pady=6,
            font=("Helvetica", 11, "bold"),
        )
        state.pack(side=tk.RIGHT)

        self.chat = scrolledtext.ScrolledText(
            shell,
            wrap=tk.WORD,
            bg="#0a171c",
            fg="#d8fbff",
            insertbackground="#9af7ff",
            relief=tk.FLAT,
            borderwidth=0,
            font=("Menlo", 13),
            padx=16,
            pady=16,
        )
        self.chat.pack(fill=tk.BOTH, expand=True, pady=(18, 14))
        self.chat.configure(state=tk.DISABLED)

        status_bar = tk.Frame(shell, bg="#071014")
        status_bar.pack(fill=tk.X, pady=(0, 12))

        last_action = tk.Label(
            status_bar,
            textvariable=self.last_action_var,
            bg="#071014",
            fg="#85c7d1",
            anchor="w",
            font=("Helvetica", 11),
        )
        last_action.pack(side=tk.LEFT, fill=tk.X, expand=True)

        controls = tk.Frame(shell, bg="#071014")
        controls.pack(fill=tk.X)

        entry = tk.Entry(
            controls,
            textvariable=self.input_var,
            bg="#0d1f25",
            fg="#e8feff",
            insertbackground="#9af7ff",
            relief=tk.FLAT,
            font=("Helvetica", 14),
        )
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=12)
        entry.bind("<Return>", lambda event: self._send_text())
        entry.focus_set()

        self.mic_button = self._button(controls, "Mic", self._start_voice)
        self.mic_button.pack(side=tk.LEFT, padx=(10, 0))

        self.speak_button = self._button(controls, "Speak", self._speak_last)
        self.speak_button.pack(side=tk.LEFT, padx=(8, 0))

        send_button = self._button(controls, "Send", self._send_text)
        send_button.pack(side=tk.LEFT, padx=(8, 0))

    def _button(self, parent: tk.Widget, text: str, command: Callable[[], None]) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg="#12333d",
            fg="#d8fbff",
            activebackground="#1c5360",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            borderwidth=0,
            padx=16,
            pady=11,
            font=("Helvetica", 12, "bold"),
        )

    def _send_text(self) -> None:
        text = self.input_var.get().strip()
        if not text:
            return
        self.input_var.set("")
        self._append("user", text)
        self._set_state("PROCESSING")
        self._run_background(lambda: self.service.send_text(text), self._handle_turn)

    def _start_voice(self) -> None:
        self._set_state("LISTENING")
        seconds = self.service.state.settings.voice_record_seconds
        self._append("assistant", f"Listening for {seconds} seconds.")
        self._run_background(
            lambda: self.service.listen_for_seconds(seconds),
            self._handle_voice_turn,
        )

    def _speak_last(self) -> None:
        self._set_state("SPEAKING")
        self._run_background(self.service.speak_last, lambda _: self._set_state("READY"))

    def _handle_voice_turn(self, turn: AssistantTurn) -> None:
        self._append("user", turn.user_text)
        self._handle_turn(turn)
        self._speak_last()

    def _handle_turn(self, turn: AssistantTurn) -> None:
        self._append("assistant", turn.result.message)
        self._set_last_action(turn)
        self._set_state("READY")

    def _set_last_action(self, turn: AssistantTurn) -> None:
        self.last_action_var.set(
            f"Last action: {turn.result.intent.value} / {turn.result.category.value}"
        )

    def _run_background(self, work: Callable[[], object], on_success: Callable[[object], None]) -> None:
        def runner() -> None:
            try:
                result = work()
            except Exception as exc:
                self.events.put(lambda: self._handle_error(exc))
                return
            self.events.put(lambda: on_success(result))

        threading.Thread(target=runner, daemon=True).start()

    def _handle_error(self, exc: Exception) -> None:
        self._append("assistant", self.service.describe_voice_failure(exc))
        self.last_action_var.set("Last action: error")
        self._set_state("READY")

    def _append(self, role: str, message: str) -> None:
        label = "You" if role == "user" else "JARVIS"
        self.chat.configure(state=tk.NORMAL)
        self.chat.insert(tk.END, f"{label}: {message}\n\n")
        self.chat.configure(state=tk.DISABLED)
        self.chat.see(tk.END)

    def _set_state(self, state: str) -> None:
        self.state_var.set(state)

    def _drain_events(self) -> None:
        while True:
            try:
                callback = self.events.get_nowait()
            except queue.Empty:
                break
            callback()
        self.root.after(100, self._drain_events)
