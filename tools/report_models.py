"""Structured models for rich local research reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ReportRequest:
    """Normalized request for a rich report."""

    topic: str
    file_type: str = "docx"
    location: str = "desktop"
    report_type: str = "general_topic_report"
    include_images: bool = True
    include_charts: bool = True


@dataclass(frozen=True)
class ReportSection:
    """One report section with paragraphs and optional highlights."""

    title: str
    paragraphs: list[str] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ImageAsset:
    """Image metadata tracked through the report pipeline."""

    path: Path
    source: str
    caption: str
    attribution: str
    relevance: str
    relevance_score: float = 0.0
    placement: str = "inline"
    section_hint: str = ""
    is_placeholder: bool = False


@dataclass(frozen=True)
class ChartAsset:
    """Generated chart image and its semantic metadata."""

    path: Path
    title: str
    chart_type: str
    legend: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class StatisticsBlock:
    """A numeric fact suitable for display as a statistic card."""

    label: str
    value: str
    unit: str = ""
    note: str = ""
    confidence: float = 1.0
    source_text: str = ""


@dataclass(frozen=True)
class FactTable:
    """Simple table model for facts, specs, and comparisons."""

    title: str
    headers: list[str]
    rows: list[list[str]]


@dataclass(frozen=True)
class ChartDefinition:
    """Chart input before rendering to an image file."""

    title: str
    chart_type: str
    labels: list[str]
    values: list[float]
    unit: str = ""
    confidence: float = 1.0


@dataclass(frozen=True)
class DataEnrichment:
    """Statistics-aware enrichment result."""

    statistics: list[StatisticsBlock] = field(default_factory=list)
    fact_table: FactTable | None = None
    comparison_table: FactTable | None = None
    chart_definitions: list[ChartDefinition] = field(default_factory=list)
    confidence_note: str = ""
    charts_allowed: bool = False


@dataclass(frozen=True)
class ReportDocument:
    """Complete rich report before export."""

    title: str
    topic: str
    report_type: str
    generated_date: str
    executive_summary: str
    sections: list[ReportSection] = field(default_factory=list)
    key_facts: FactTable | None = None
    tables: list[FactTable] = field(default_factory=list)
    images: list[ImageAsset] = field(default_factory=list)
    charts: list[ChartAsset] = field(default_factory=list)
    statistics: list[StatisticsBlock] = field(default_factory=list)
    conclusion: str = ""
    sources: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ExportResult:
    """Exporter result with support for graceful fallback."""

    success: bool
    path: Path | None
    requested_format: str
    actual_format: str
    message: str
    fallback_used: bool = False
