"""Research-driven document generation pipeline for local JARVIS files."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from tools.file_writer import SafeFileWriter, sanitize_filename
from tools.result import ToolResult


@dataclass(frozen=True)
class DocumentRequest:
    """Structured document creation request."""

    topic: str
    file_type: str = "md"
    location: str = "desktop"
    template: str = "general"


@dataclass(frozen=True)
class ResearchBundle:
    """Raw gathered research before summarization and structuring."""

    topic: str
    template: str
    sources: list[str]
    notes: list[str]


@dataclass(frozen=True)
class ResearchSummary:
    """Condensed research ready for document structuring."""

    topic: str
    template: str
    title: str
    introduction: str
    sections: dict[str, list[str]] = field(default_factory=dict)
    bullet_facts: list[str] = field(default_factory=list)
    conclusion: str = ""


@dataclass(frozen=True)
class StructuredDocument:
    """Final structured content before file output."""

    title: str
    sections: list[tuple[str, list[str] | str]]


class ResearchProvider(Protocol):
    """Pluggable research source for future web/OpenAI/local-memory adapters."""

    def gather(self, topic: str, template: str) -> ResearchBundle:
        """Gather raw research notes for a topic."""


class PlaceholderResearchProvider:
    """Deterministic local research provider ready for future adapters."""

    def gather(self, topic: str, template: str) -> ResearchBundle:
        clean_topic = " ".join(topic.strip().split())
        notes = [
            f"{clean_topic} is the requested research subject.",
            "This local-first version prepares a structured brief without live web search.",
            "Future adapters can add OpenAI Responses API research, web search, and local notes.",
        ]
        if template == "car_product":
            notes.extend(
                [
                    f"Cover origin, design or product evolution, notable variants, and practical relevance for {clean_topic}.",
                    "Include model/type/category sections when reliable research is connected.",
                ]
            )
        elif template == "company_brand":
            notes.extend(
                [
                    f"Cover brand identity, history, products or services, market position, and key facts for {clean_topic}.",
                    "Include milestones and categories when reliable research is connected.",
                ]
            )
        elif template == "biography_person":
            notes.extend(
                [
                    f"Cover background, career, key achievements, impact, and legacy for {clean_topic}.",
                    "Use verified dates and biographical details when reliable research is connected.",
                ]
            )
        else:
            notes.extend(
                [
                    f"Cover overview, background, important facts, categories, and conclusion for {clean_topic}.",
                    "Use verified sources when research integration is enabled.",
                ]
            )
        return ResearchBundle(
            topic=clean_topic,
            template=template,
            sources=["local placeholder research pipeline"],
            notes=notes,
        )


class TopicExtractor:
    """Extract and normalize document topics from user requests."""

    def extract(self, user_request: str) -> str:
        normalized = " ".join(user_request.strip().split())
        lowered = normalized.lower()
        markers = (
            "information about ",
            "research about ",
            "document about ",
            "report about ",
            "raport despre ",
            "file about ",
            "despre ",
            "about ",
        )
        topic = normalized
        for marker in markers:
            index = lowered.find(marker)
            if index >= 0:
                topic = normalized[index + len(marker) :]
                break
        return self.clean(topic)

    def clean(self, topic: str) -> str:
        cleanup_markers = (
            " and create",
            " and make",
            " and save",
            " and generate",
            " with images",
            " with charts",
            " with statistics",
            " cu imagini",
            " cu grafice",
            " cu statistici",
            " as a full report",
            " as a report",
            " ca raport",
            " as a structured document",
            " as a document",
            " as document",
            " as a file",
            " as file",
            " on my desktop",
            " on desktop",
            " to my desktop",
            " to desktop",
            " in documents",
            " on documents",
            " as docx",
            " as markdown",
            " as txt",
            " docx",
            " markdown",
            " txt",
        )
        cleaned = topic.strip(" .,!?:;")
        lowered = cleaned.lower()
        for marker in cleanup_markers:
            index = lowered.find(marker)
            if index >= 0:
                cleaned = cleaned[:index]
                lowered = cleaned.lower()
        return " ".join(word.capitalize() if word.islower() else word for word in cleaned.split())


class ResearchSummarizer:
    """Summarize gathered research into stable document-ready content."""

    def summarize(self, bundle: ResearchBundle) -> ResearchSummary:
        section_map = self._sections_for_template(bundle.template, bundle.topic)
        facts = [
            f"Topic: {bundle.topic}.",
            f"Template: {bundle.template}.",
            "Research status: local structured placeholder, ready for live-source expansion.",
        ]
        research_notes = [note for note in bundle.notes if note]
        section_map = {
            **section_map,
            "Research Notes": research_notes,
        }
        return ResearchSummary(
            topic=bundle.topic,
            template=bundle.template,
            title=f"{bundle.topic} Research Brief",
            introduction=(
                f"This document summarizes available structured research notes about {bundle.topic}. "
                "It is organized for quick reading and later source enrichment."
            ),
            sections=section_map,
            bullet_facts=facts,
            conclusion=(
                f"{bundle.topic} has been organized into a reusable research document. "
                "Future web research can replace placeholder notes with verified details."
            ),
        )

    def _sections_for_template(self, template: str, topic: str) -> dict[str, list[str]]:
        if template == "biography_person":
            return {
                "Background": [f"Introduce {topic}'s background and context."],
                "Career / Work": [f"Summarize major work, roles, or public contributions related to {topic}."],
                "Key Achievements": [f"List important achievements once verified research is available."],
                "Impact": [f"Explain why {topic} matters."],
            }
        if template == "company_brand":
            return {
                "Brand Overview": [f"Describe what {topic} is known for."],
                "History": [f"Summarize the origin and evolution of {topic}."],
                "Products / Services": [f"List major products, services, or business areas for {topic}."],
                "Market Position": [f"Explain the role of {topic} in its market or culture."],
            }
        if template == "car_product":
            return {
                "Product Overview": [f"Describe the product, model, or vehicle identity of {topic}."],
                "History": [f"Summarize the development and evolution of {topic}."],
                "Models / Types / Categories": [f"List notable models, variants, generations, or categories for {topic}."],
                "Notable Features": [f"Highlight design, performance, technology, or practical traits of {topic}."],
            }
        return {
            "Overview": [f"Explain the core idea or identity of {topic}."],
            "Background": [f"Provide context and historical development for {topic}."],
            "Main Points": [f"Organize the most important points about {topic}."],
            "Categories": [f"List relevant types, groups, or related areas for {topic}."],
        }


class DocumentStructurer:
    """Build final document structure using topic templates."""

    def structure(self, summary: ResearchSummary) -> StructuredDocument:
        sections: list[tuple[str, list[str] | str]] = [
            ("Introduction", summary.introduction),
        ]
        sections.extend(summary.sections.items())
        sections.append(("Bullet Facts", summary.bullet_facts))
        sections.append(("Conclusion", summary.conclusion))
        return StructuredDocument(title=summary.title, sections=sections)


class DocumentRenderer:
    """Render structured documents to Markdown-like text."""

    def render(self, document: StructuredDocument, file_type: str = "md") -> str:
        markdown = self._markdown(document)
        if self._normalize_file_type(file_type) == "txt":
            return markdown.replace("# ", "").replace("## ", "").replace("- ", "  - ")
        return markdown

    def _markdown(self, document: StructuredDocument) -> str:
        parts = [f"# {document.title}"]
        for title, body in document.sections:
            if isinstance(body, str):
                parts.append(f"## {title}\n{body}")
            else:
                parts.append(f"## {title}\n" + "\n".join(f"- {item}" for item in body))
        return "\n\n".join(parts) + "\n"

    def _normalize_file_type(self, file_type: str) -> str:
        value = (file_type or "md").strip().lower().removeprefix(".")
        if value in {"text", "txt"}:
            return "txt"
        if value in {"doc", "word", "docx"}:
            return "docx"
        return "md"


class DocumentGenerator:
    """Coordinate research, summary, structure, render, and safe file output."""

    def __init__(
        self,
        file_writer: SafeFileWriter,
        research_provider: ResearchProvider | None = None,
        topic_extractor: TopicExtractor | None = None,
        summarizer: ResearchSummarizer | None = None,
        structurer: DocumentStructurer | None = None,
        renderer: DocumentRenderer | None = None,
        long_document_threshold: int = 12000,
    ) -> None:
        self.file_writer = file_writer
        self.research_provider = research_provider or PlaceholderResearchProvider()
        self.topic_extractor = topic_extractor or TopicExtractor()
        self.summarizer = summarizer or ResearchSummarizer()
        self.structurer = structurer or DocumentStructurer()
        self.renderer = renderer or DocumentRenderer()
        self.long_document_threshold = long_document_threshold

    def create_document(
        self,
        topic: str,
        file_type: str = "md",
        location: str = "desktop",
        confirmed: bool = False,
    ) -> ToolResult:
        request = self.prepare_request(topic, file_type, location)
        if not request.topic:
            return ToolResult(False, "I need a topic before I can create a document.")

        content = self.generate_content(request)
        if len(content) > self.long_document_threshold and not confirmed:
            return ToolResult(
                False,
                self.preview_document(request).message
                + "\nDocumentul este lung. Spune explicit să continui salvarea.",
                {
                    "tool": "create_document",
                    "topic": request.topic,
                    "file_type": request.file_type,
                    "location": request.location,
                    "decision": "requires_confirmation",
                },
                requires_confirmation=True,
            )

        filename = self.suggest_filename(request.topic, request.file_type)
        if request.file_type == "txt":
            result = self.file_writer.save_text_file(filename, content, request.location)
        elif request.file_type == "docx":
            result = self.file_writer.save_docx_file(filename, content, request.location)
        else:
            result = self.file_writer.save_markdown_file(filename, content, request.location)

        if not result.success:
            return result

        path = (result.details or {}).get("path", "")
        return ToolResult(
            True,
            (
                f"Document creat.\n"
                f"Subiect: {request.topic}\n"
                f"Șablon: {request.template}\n"
                f"Tip fișier: .{request.file_type}\n"
                f"Locație: {path}\n"
                "Structură: title, introduction, main sections, bullet facts, conclusion."
            ),
            {
                "topic": request.topic,
                "file_type": request.file_type,
                "path": path,
                "location": request.location,
                "template": request.template,
            },
        )

    def preview_document(
        self,
        request: DocumentRequest,
    ) -> ToolResult:
        content = self.generate_content(request)
        lines = content.splitlines()
        preview_lines = "\n".join(lines[:16])
        if len(lines) > 16:
            preview_lines += "\n..."
        return ToolResult(
            True,
            (
                "Preview document. Nu am salvat nimic încă.\n"
                f"Subiect: {request.topic}\n"
                f"Șablon: {request.template}\n"
                f"Format: .{request.file_type}\n"
                f"Locație țintă: {request.location}\n"
                f"Conținut estimat: {len(content)} caractere\n\n"
                f"{preview_lines}"
            ),
            {
                "topic": request.topic,
                "file_type": request.file_type,
                "location": request.location,
                "template": request.template,
                "preview": "true",
            },
        )

    def prepare_request(
        self,
        topic: str,
        file_type: str = "md",
        location: str = "desktop",
    ) -> DocumentRequest:
        clean_topic = self.topic_extractor.clean(topic)
        return DocumentRequest(
            topic=clean_topic,
            file_type=self._normalize_file_type(file_type),
            location=location or "desktop",
            template=self.detect_template(clean_topic),
        )

    def generate_content(self, topic_or_request: str | DocumentRequest, file_type: str = "md") -> str:
        if isinstance(topic_or_request, DocumentRequest):
            request = topic_or_request
        else:
            request = self.prepare_request(topic_or_request, file_type)
        bundle = self.research_provider.gather(request.topic, request.template)
        summary = self.summarizer.summarize(bundle)
        document = self.structurer.structure(summary)
        return self.renderer.render(document, request.file_type)

    def suggest_filename(self, topic: str, file_type: str = "md") -> str:
        suffix = "Research" if self._normalize_file_type(file_type) == "docx" else "Overview"
        return sanitize_filename(f"{topic}_{suffix}")

    def detect_template(self, topic: str) -> str:
        normalized = topic.lower()
        car_terms = {
            "porsche",
            "ferrari",
            "lamborghini",
            "tesla",
            "bmw",
            "mercedes",
            "audi",
            "car",
            "vehicle",
            "model",
        }
        company_terms = {
            "apple",
            "google",
            "microsoft",
            "openai",
            "amazon",
            "meta",
            "brand",
            "company",
        }
        person_markers = {"biography", "person", "ceo", "founder"}
        if any(term in normalized for term in person_markers):
            return "biography_person"
        if any(term in normalized for term in car_terms):
            return "car_product"
        if any(term in normalized for term in company_terms):
            return "company_brand"
        return "general"

    def _normalize_file_type(self, file_type: str) -> str:
        value = (file_type or "md").strip().lower().removeprefix(".")
        if value in {"markdown", "md"}:
            return "md"
        if value in {"doc", "word", "docx"}:
            return "docx"
        if value in {"text", "txt"}:
            return "txt"
        return "md"
