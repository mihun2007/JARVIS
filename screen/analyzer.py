"""OpenAI-powered screen analysis on explicit user request."""

from __future__ import annotations

import base64
from dataclasses import dataclass

from app.config import Settings
from brain.openai_client import OpenAIResponsesClient, OpenAIUnavailableError
from screen.capture import ScreenCapture, ScreenCaptureError


class ScreenAnalysisError(RuntimeError):
    """Raised when JARVIS cannot analyze the current screen."""


@dataclass
class ScreenAnalyzer:
    """Capture the screen and ask a vision-capable model to analyze it."""

    settings: Settings
    capture: ScreenCapture
    client: OpenAIResponsesClient

    def is_available(self) -> bool:
        return self.settings.screen_enabled and self.client.is_configured

    def analyze(self, user_question: str) -> str:
        """Analyze the current screen and return concise Romanian guidance."""
        if not self.settings.screen_enabled:
            raise ScreenAnalysisError("Analiza ecranului este dezactivată.")
        if not self.client.is_configured:
            raise ScreenAnalysisError(
                "Nu pot analiza ecranul fără OpenAI configurat. Verifică OPENAI_API_KEY în .env."
            )

        try:
            screenshot = self.capture.capture()
        except ScreenCaptureError as exc:
            raise ScreenAnalysisError(str(exc)) from exc

        image_data = base64.b64encode(screenshot.read_bytes()).decode("ascii")
        prompt = self._build_prompt(user_question)
        input_items = [
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": prompt},
                    {
                        "type": "input_image",
                        "image_url": f"data:image/png;base64,{image_data}",
                        "detail": self.settings.screen_image_detail,
                    },
                ],
            }
        ]

        try:
            response = self.client.create_response(
                input_items=input_items,
                tools=[],
                model=self.settings.screen_model,
                reasoning={"effort": self.settings.screen_reasoning_effort},
                max_output_tokens=self.settings.screen_max_output_tokens,
            )
        except OpenAIUnavailableError as exc:
            raise ScreenAnalysisError(str(exc)) from exc

        text = self._extract_output_text(response)
        if not text:
            raise ScreenAnalysisError("Am capturat ecranul, dar nu am primit o analiză clară.")
        return text

    def _build_prompt(self, user_question: str) -> str:
        return (
            "Ești JARVIS, asistent local pentru Mihail. Analizezi un screenshot al ecranului.\n\n"
            "Reguli stricte de acuratețe:\n"
            "1. Răspunde în română.\n"
            "2. Mai întâi citește textul vizibil din screenshot. Textul de pe ecran are prioritate "
            "peste presupuneri vizuale.\n"
            "3. Pentru branduri, logo-uri, modele de mașini, aplicații sau erori, nu ghici. "
            "Dacă pe ecran scrie Porsche, spune Porsche. Dacă nu poți citi clar, spune că nu ești sigur.\n"
            "4. Separă ce este sigur de ce este posibil. Folosește formulări ca: "
            "'Sunt sigur că...', 'Pare să fie...', 'Nu pot confirma...'.\n"
            "5. Dacă utilizatorul întreabă 'ce este asta', identifică obiectul doar dacă ai dovezi "
            "vizuale sau textuale clare. Nu inventa mărci.\n"
            "6. Dacă este o problemă tehnică, explică pașii exacți, în ordine, fără jargon inutil.\n"
            "7. Nu spune că ai citit un text dacă textul nu este vizibil clar.\n\n"
            "Format recomandat:\n"
            "- Observ: ...\n"
            "- Text vizibil: ...\n"
            "- Răspuns: ...\n"
            "- Pași: ...\n\n"
            f"Întrebarea utilizatorului: {user_question}"
        )

    def _extract_output_text(self, response: object) -> str:
        output_text = self._get_attr(response, "output_text")
        if output_text:
            return str(output_text).strip()

        chunks = []
        for item in self._get_attr(response, "output") or []:
            if self._get_attr(item, "type") != "message":
                continue
            for content in self._get_attr(item, "content") or []:
                if self._get_attr(content, "type") in {"output_text", "text"}:
                    text = self._get_attr(content, "text")
                    if text:
                        chunks.append(str(text))
        return "\n".join(chunks).strip()

    def _get_attr(self, item: object, name: str) -> object:
        if isinstance(item, dict):
            return item.get(name)
        return getattr(item, name, None)
