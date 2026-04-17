"""UI-independent assistant service layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional

from app.state import AppState
from brain.router import CommandRouter
from brain.router_types import Intent, IntentCategory, RouteResult
from safety.tool_executor import PendingAction
from screen.analyzer import ScreenAnalysisError, ScreenAnalyzer
from voice.interaction import VoiceInteraction, VoiceTurn


@dataclass(frozen=True)
class ChatMessage:
    """One chat history entry."""

    role: str
    content: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class AssistantTurn:
    """Result of a text or voice assistant turn."""

    user_text: str
    result: RouteResult
    voice_turn: Optional[VoiceTurn] = None


class AssistantService:
    """Backend facade consumed by console and desktop UIs."""

    def __init__(
        self,
        router: CommandRouter,
        state: AppState,
        voice: Optional[VoiceInteraction] = None,
        screen_analyzer: Optional[ScreenAnalyzer] = None,
    ) -> None:
        self.router = router
        self.state = state
        self.voice = voice
        self.screen_analyzer = screen_analyzer
        self.history: List[ChatMessage] = []
        self.last_result: Optional[RouteResult] = None
        self.pending_action: Optional[PendingAction] = None

    def send_text(self, text: str) -> AssistantTurn:
        user_text = text.strip()
        if self._is_confirmation(user_text):
            result = self._confirm_pending_action()
            self.history.append(ChatMessage("user", user_text))
            self.history.append(ChatMessage("assistant", result.message))
            self.last_result = result
            return AssistantTurn(user_text=user_text, result=result)

        if self._is_screen_question(user_text):
            result = self._analyze_screen(user_text)
            self.history.append(ChatMessage("user", user_text))
            self.history.append(ChatMessage("assistant", result.message))
            self.last_result = result
            return AssistantTurn(user_text=user_text, result=result)

        result = self.router.route(user_text)
        self._capture_pending_action(user_text, result)
        self.history.append(ChatMessage("user", user_text))
        self.history.append(ChatMessage("assistant", result.message))
        self.last_result = result
        return AssistantTurn(user_text=user_text, result=result)

    def listen_once(self) -> AssistantTurn:
        if not self.state.settings.voice_enabled:
            raise RuntimeError("Voice mode is off. Set JARVIS_VOICE_ENABLED=true to enable it.")
        if self.voice is None:
            raise RuntimeError("Voice mode is not available.")

        voice_turn = self.voice.listen_once()
        assistant_turn = self.send_text(voice_turn.transcript)
        return AssistantTurn(
            user_text=assistant_turn.user_text,
            result=assistant_turn.result,
            voice_turn=voice_turn,
        )

    def listen_for_seconds(self, seconds: int) -> AssistantTurn:
        if not self.state.settings.voice_enabled:
            raise RuntimeError("Voice mode is off. Set JARVIS_VOICE_ENABLED=true to enable it.")
        if self.voice is None:
            raise RuntimeError("Voice mode is not available.")

        voice_turn = self.voice.listen_for_seconds(seconds)
        assistant_turn = self.send_text(voice_turn.transcript)
        return AssistantTurn(
            user_text=assistant_turn.user_text,
            result=assistant_turn.result,
            voice_turn=voice_turn,
        )

    def speak_last(self) -> None:
        if self.voice is None:
            raise RuntimeError("Voice mode is not available.")
        if self.last_result is None:
            raise RuntimeError("There is no assistant response to speak yet.")
        self.voice.speak(self.last_result.message)

    def describe_voice_failure(self, exc: Exception) -> str:
        if self.voice is not None:
            return self.voice.describe_failure(exc)
        return str(exc)

    def startup_greeting(self) -> str:
        """Return a Romanian, time-aware startup greeting."""
        name = self.state.settings.user_name.strip() or "Mihail"
        hour = datetime.now().hour
        if 5 <= hour < 11:
            greeting = "Bună dimineața"
        elif 11 <= hour < 18:
            greeting = "Bună ziua"
        elif 18 <= hour < 23:
            greeting = "Bună seara"
        else:
            greeting = "Bună noaptea"
        return f"{greeting}, {name}. Sunt online și gata să te ajut."

    def _analyze_screen(self, user_text: str) -> RouteResult:
        if self.screen_analyzer is None:
            return RouteResult(
                intent=Intent.ANSWER_GENERAL_QUESTION,
                category=IntentCategory.GENERAL_AI_QUESTION,
                message="Nu am modulul de analiză a ecranului conectat.",
                handled=False,
            )

        try:
            answer = self.screen_analyzer.analyze(user_text)
        except ScreenAnalysisError as exc:
            return RouteResult(
                intent=Intent.ANSWER_GENERAL_QUESTION,
                category=IntentCategory.GENERAL_AI_QUESTION,
                message=str(exc),
                handled=False,
            )

        return RouteResult(
            intent=Intent.ANSWER_GENERAL_QUESTION,
            category=IntentCategory.GENERAL_AI_QUESTION,
            message=answer,
            handled=True,
            details={"mode": "screen_analysis"},
        )

    def _is_screen_question(self, text: str) -> bool:
        normalized = " ".join(text.strip().lower().split())
        phrases = {
            "ce vezi pe ecran",
            "uita-te la ecran",
            "uită-te la ecran",
            "analizeaza ecranul",
            "analizează ecranul",
            "vezi ecranul",
            "ce este pe ecran",
            "ce este asta",
            "ce e asta",
            "ce este acest lucru",
            "ce este aceasta",
            "ce este această",
            "cum rezolv asta",
            "cum rezolv problema asta",
            "ce fac aici",
            "spune-mi ce vezi",
            "look at my screen",
            "analyze my screen",
            "what is on my screen",
            "what is this",
            "how do i fix this",
        }
        return any(phrase in normalized for phrase in phrases)

    def _capture_pending_action(self, user_text: str, result: RouteResult) -> None:
        if not result.details or result.details.get("decision") != "requires_confirmation":
            return

        tool_name = result.details.get("tool")
        if not tool_name:
            return

        arguments = {}
        if tool_name == "open_url" and result.details.get("url"):
            arguments["url"] = result.details["url"]
        if tool_name == "close_app" and result.details.get("app_name"):
            arguments["app_name"] = result.details["app_name"]
        if tool_name == "run_workflow" and result.details.get("workflow"):
            arguments["name"] = result.details["workflow"]
        if tool_name in {"create_document", "create_report"}:
            for key in ("topic", "file_type", "location", "include_images", "include_charts"):
                if result.details.get(key):
                    arguments[key] = result.details[key]

        self.pending_action = PendingAction(
            user_request=user_text,
            tool_name=tool_name,
            arguments=arguments,
        )

    def _confirm_pending_action(self) -> RouteResult:
        if self.pending_action is None:
            return self.router.route("yes")

        action = self.pending_action
        self.pending_action = None
        if action.tool_name == "run_workflow":
            workflow_name = str(action.arguments.get("name", "")).replace("_", " ").strip()
            if workflow_name and not self.router.workflow_or_learned_command_exists(workflow_name):
                return RouteResult(
                    intent=Intent.OPEN_WORK_SETUP,
                    category=IntentCategory.WORKFLOW_COMMAND,
                    message=(
                        f"Nu cunosc workflow-ul '{workflow_name}'. Dacă vrei să salvez setupul curent, "
                        f"spune: 'Jarvis, save this setup as {workflow_name}'."
                    ),
                    handled=False,
                    details={"workflow": workflow_name},
                )
            if workflow_name:
                return self.router.route(workflow_name)

        tool_result = self.router.tool_executor.execute(
            action.user_request,
            action.tool_name,
            action.arguments,
            confirmed=True,
        )
        result = self.router.result_from_tool(
            tool_result,
            action.tool_name,
        )
        return result

    def _is_confirmation(self, text: str) -> bool:
        return text.strip().lower() in {
            "yes",
            "y",
            "confirm",
            "ok",
            "go ahead",
            "proceed",
            "da",
            "confirm",
            "confirma",
            "confirmă",
            "sigur",
        }
