"""Rich research report pipeline for local JARVIS outputs."""

from __future__ import annotations

from datetime import datetime

from tools.asset_manager import ReportAssetManager
from tools.chart_generator import ChartGenerator
from tools.document_generator import PlaceholderResearchProvider, ResearchProvider, TopicExtractor
from tools.file_writer import SafeFileWriter
from tools.image_manager import ImageAssetPipeline
from tools.report_exporter import ReportExporter
from tools.report_models import DataEnrichment, ReportDocument, ReportRequest, ReportSection
from tools.report_templates import ReportTemplateLibrary
from tools.result import ToolResult
from tools.statistics_extractor import StatisticsExtractor
from tools.table_builder import TableBuilder


class ReportGenerator:
    """Coordinate rich report research, assets, charts, layout, and export."""

    def __init__(
        self,
        file_writer: SafeFileWriter,
        research_provider: ResearchProvider | None = None,
        topic_extractor: TopicExtractor | None = None,
        templates: ReportTemplateLibrary | None = None,
        statistics_extractor: StatisticsExtractor | None = None,
        table_builder: TableBuilder | None = None,
        asset_manager: ReportAssetManager | None = None,
        image_pipeline: ImageAssetPipeline | None = None,
        chart_generator: ChartGenerator | None = None,
        exporter: ReportExporter | None = None,
    ) -> None:
        self.file_writer = file_writer
        self.research_provider = research_provider or PlaceholderResearchProvider()
        self.topic_extractor = topic_extractor or TopicExtractor()
        self.templates = templates or ReportTemplateLibrary()
        self.statistics_extractor = statistics_extractor or StatisticsExtractor()
        self.table_builder = table_builder or TableBuilder()
        self.asset_manager = asset_manager or ReportAssetManager(file_writer.resolver.data_dir)
        self.image_pipeline = image_pipeline or ImageAssetPipeline(self.asset_manager)
        self.chart_generator = chart_generator or ChartGenerator(self.asset_manager)
        self.exporter = exporter or ReportExporter(file_writer.resolver)

    def create_report(
        self,
        topic: str,
        file_type: str = "docx",
        location: str = "desktop",
        include_images: bool = True,
        include_charts: bool = True,
    ) -> ToolResult:
        request = self.prepare_request(topic, file_type, location, include_images, include_charts)
        if not request.topic:
            return ToolResult(False, "Am nevoie de un subiect pentru raport.")

        report = self.build_report(request)
        export = self.exporter.export(report, request.file_type, request.location)
        if not export.success or export.path is None:
            return ToolResult(False, export.message)

        details = {
            "topic": report.topic,
            "file_type": export.actual_format,
            "requested_file_type": export.requested_format,
            "path": str(export.path),
            "location": request.location,
            "report_type": report.report_type,
            "sections": str(len(report.sections)),
            "images": str(len(report.images)),
            "charts": str(len(report.charts)),
            "tables": str(len(report.tables) + (1 if report.key_facts else 0)),
            "statistics": str(len(report.statistics)),
            "fallback_used": str(export.fallback_used).lower(),
            "quality_notes": self._quality_notes(report),
        }
        message = (
            f"Am creat raportul despre {report.topic}.\n"
            f"Tip raport: {report.report_type.replace('_', ' ')}\n"
            f"Format: .{export.actual_format}"
            + (f" (fallback de la .{export.requested_format})" if export.fallback_used else "")
            + f"\nSecțiuni: {len(report.sections)}\n"
            f"Imagini: {len(report.images)}\n"
            f"Charts: {len(report.charts)}\n"
            f"Tabele: {details['tables']}\n"
            f"Salvat aici: {export.path}"
        )
        if not report.charts and request.include_charts:
            message += "\nNu am inclus charts deoarece nu am găsit date numerice suficient de sigure."
        quality_notes = details["quality_notes"]
        if quality_notes:
            message += f"\nNote calitate: {quality_notes}"
        return ToolResult(True, message, details)

    def preview_report(
        self,
        topic: str,
        file_type: str = "docx",
        location: str = "desktop",
        include_images: bool = True,
        include_charts: bool = True,
    ) -> ToolResult:
        request = self.prepare_request(topic, file_type, location, include_images, include_charts)
        report = self.build_report(request)
        lines = [
            "Preview raport rich. Nu am salvat nimic încă.",
            f"Subiect: {report.topic}",
            f"Tip raport: {report.report_type.replace('_', ' ')}",
            f"Format țintă: .{request.file_type}",
            f"Locație țintă: {request.location}",
            f"Secțiuni: {len(report.sections)}",
            f"Imagini: {len(report.images)}",
            f"Charts: {len(report.charts)}",
            f"Tabele: {len(report.tables) + (1 if report.key_facts else 0)}",
            "Pași pipeline: topic extraction, research, structure, assets, statistics, charts, composition, export.",
        ]
        return ToolResult(
            True,
            "\n".join(lines),
            {
                "topic": report.topic,
                "file_type": request.file_type,
                "location": request.location,
                "report_type": report.report_type,
                "preview": "true",
            },
        )

    def prepare_request(
        self,
        topic: str,
        file_type: str = "docx",
        location: str = "desktop",
        include_images: bool = True,
        include_charts: bool = True,
    ) -> ReportRequest:
        clean_topic = self.topic_extractor.clean(topic)
        report_type = self.templates.detect(clean_topic)
        return ReportRequest(
            topic=clean_topic,
            file_type=self._normalize_file_type(file_type),
            location=location or "desktop",
            report_type=report_type,
            include_images=include_images,
            include_charts=include_charts,
        )

    def build_report(self, request: ReportRequest) -> ReportDocument:
        asset_folder = self.asset_manager.create_report_folder(request.topic)
        bundle = self.research_provider.gather(request.topic, request.report_type)
        enrichment = self.statistics_extractor.enrich(request.topic, bundle.notes)
        stats = enrichment.statistics
        chart_definitions = enrichment.chart_definitions if enrichment.charts_allowed else []
        images = self.image_pipeline.gather(request.topic, request.report_type, asset_folder) if request.include_images else []
        charts = (
            self.chart_generator.generate(chart_definitions, asset_folder)
            if request.include_charts and chart_definitions
            else []
        )
        key_facts = self.table_builder.key_facts(
            request.topic,
            request.report_type,
            stats,
            enrichment.confidence_note,
        )
        spec_table = self.table_builder.specifications(request.topic)
        analyst_table = self.table_builder.analyst_matrix(request.topic, request.report_type)
        tables = [
            table
            for table in (
                enrichment.fact_table,
                enrichment.comparison_table,
                spec_table,
                analyst_table,
            )
            if table is not None
        ]
        sections = self.templates.sections(request.topic, request.report_type)
        statistics_section = self._statistics_section(enrichment, bool(charts))
        if statistics_section is not None:
            sections = [*sections[:4], statistics_section, *sections[4:]]
        sources = [*bundle.sources, "Sources section placeholder for future verified references."]
        return ReportDocument(
            title=self._report_title(request.topic, request.report_type),
            topic=request.topic,
            report_type=request.report_type,
            generated_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            executive_summary=self._executive_summary(request.topic, request.report_type, bool(stats), bool(charts)),
            sections=sections,
            key_facts=key_facts,
            tables=tables,
            images=images,
            charts=charts,
            statistics=stats,
            conclusion=self._conclusion(request.topic, request.report_type, bool(charts)),
            sources=sources,
        )

    def _quality_notes(self, report: ReportDocument) -> str:
        notes = []
        if not report.images:
            notes.append("images omitted when no trusted informational image was available")
        if not report.charts and report.statistics:
            notes.append("numeric data kept table-only to avoid weak charts")
        if any(stat.confidence < 0.75 for stat in report.statistics):
            notes.append("some statistics are draft/approximate and marked with confidence notes")
        return "; ".join(notes)

    def _statistics_section(self, enrichment: DataEnrichment, charts_created: bool) -> ReportSection | None:
        if not enrichment.statistics:
            return None
        chart_line = (
            "Chart-ready datasets met the confidence threshold and were rendered visually."
            if charts_created
            else "Charts were intentionally omitted because the available numeric data is better represented as tables."
        )
        bullets = [
            f"{fact.label}: {fact.value} {fact.unit}".strip() + f" (confidence {fact.confidence:.2f})"
            for fact in enrichment.statistics[:6]
        ]
        return ReportSection(
            "Statistics and Data",
            [
                enrichment.confidence_note,
                chart_line,
                "This section separates measured facts from interpretation so the report does not imply more precision than the data supports.",
            ],
            bullets,
        )

    def _report_title(self, topic: str, report_type: str) -> str:
        if report_type == "car_report":
            return f"{topic}: Performance, Positioning, and Design Analysis"
        if report_type == "company_report":
            return f"{topic}: Company Profile and Strategic Snapshot"
        if report_type == "biography_report":
            return f"{topic}: Profile, Work, and Influence Report"
        if report_type == "product_report":
            return f"{topic}: Product Analysis and Market Readout"
        return f"{topic}: Research Brief and Analyst Notes"

    def _executive_summary(self, topic: str, report_type: str, has_stats: bool, has_charts: bool) -> str:
        if report_type == "car_report":
            chart_note = "The included charts translate the available seeded performance data into a quick visual read." if has_charts else "The current report is qualitative because reliable numeric data was not available locally."
            stat_note = "Key specifications are separated from interpretation so the reader can distinguish facts from analyst judgment." if has_stats else "Specification fields are ready for live-source enrichment."
            return (
                f"{topic} is positioned as a focused, track-biased performance machine where aerodynamic efficiency, "
                "driver feedback, and repeatable lap pace matter more than broad everyday versatility. "
                f"{stat_note} {chart_note} The report is intentionally structured like an analyst brief: first the position, "
                "then the technical evidence, then the practical ownership implications."
            )
        return (
            f"This report frames {topic} as a decision-ready analyst brief rather than a loose note dump. "
            "It separates overview, evidence, structured facts, interpretation, and next-source placeholders so future "
            "live research can strengthen the same document without changing the format."
        )

    def _conclusion(self, topic: str, report_type: str, has_charts: bool) -> str:
        if report_type == "car_report":
            chart_note = "The visual data reinforces the main point: the story is balanced between power, aero, and track systems." if has_charts else "The next improvement is to attach verified performance datasets and source citations."
            return (
                f"The analyst takeaway is that {topic} should be evaluated as a precision track instrument, not just as a faster trim. "
                "Its premium appeal comes from the way engineering choices create a coherent purpose: sharper response, stronger aero, "
                f"and a more demanding but more rewarding driving envelope. {chart_note}"
            )
        return (
            f"{topic} is now organized into a report structure suitable for refinement, citation, and presentation. "
            "The strongest next step is to connect verified sources, replace placeholders with attributed assets, and add current data."
        )

    def _normalize_file_type(self, file_type: str) -> str:
        value = (file_type or "docx").strip().lower().removeprefix(".")
        if value in {"pdf"}:
            return "pdf"
        if value in {"md", "markdown"}:
            return "md"
        if value in {"txt", "text"}:
            return "txt"
        return "docx"
