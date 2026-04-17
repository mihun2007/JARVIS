import zipfile

from tools.asset_manager import ReportAssetManager
from tools.chart_generator import ChartGenerator
from tools.file_writer import SafeFileWriter, SafeOutputResolver
from tools.image_manager import ImageAssetPipeline, ImageSelectionPolicy
from tools.report_exporter import ReportExporter
from tools.report_generator import ReportGenerator
from tools.report_models import ChartDefinition, ImageAsset
from tools.document_generator import ResearchBundle
from tools.statistics_extractor import StatisticsExtractor
from tools.table_builder import TableBuilder


def make_report_generator(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    resolver = SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home)
    writer = SafeFileWriter(resolver)
    return ReportGenerator(writer), desktop


def test_report_asset_folder_creation(tmp_path):
    manager = ReportAssetManager(tmp_path / "data")

    folder = manager.create_report_folder("Porsche 911 GT3 RS")

    assert folder.exists()
    assert folder.parent == tmp_path / "data" / "report_assets"


def test_chart_generation_creates_png(tmp_path):
    manager = ReportAssetManager(tmp_path / "data")
    folder = manager.create_report_folder("Charts")
    generator = ChartGenerator(manager)

    charts = generator.generate(
        [ChartDefinition("Performance", "bar", ["A", "B", "C"], [10, 20, 30], confidence=0.9)],
        folder,
    )

    assert len(charts) == 1
    assert charts[0].path.exists()
    assert charts[0].path.read_bytes().startswith(b"\x89PNG")


def test_chart_generator_skips_weak_or_subjective_charts(tmp_path):
    manager = ReportAssetManager(tmp_path / "data")
    folder = manager.create_report_folder("Charts")
    generator = ChartGenerator(manager)

    charts = generator.generate(
        [
            ChartDefinition("Weak", "bar", ["A", "B", "C"], [1, 2, 3], confidence=0.4),
            ChartDefinition("Subjective Pie", "pie", ["A", "B", "C"], [40, 30, 30], confidence=0.8),
            ChartDefinition("Strong", "bar", ["A", "B", "C"], [10, 20, 30], confidence=0.9),
            ChartDefinition("Strong 2", "line", ["A", "B", "C"], [10, 15, 18], confidence=0.9),
            ChartDefinition("Over Budget", "bar", ["A", "B", "C"], [3, 4, 5], confidence=0.9),
        ],
        folder,
    )

    assert [chart.title for chart in charts] == ["Strong", "Strong 2"]


def test_image_pipeline_creates_embeddable_placeholder(tmp_path):
    manager = ReportAssetManager(tmp_path / "data")
    folder = manager.create_report_folder("Porsche")
    pipeline = ImageAssetPipeline(manager)

    images = pipeline.gather("Porsche", "car_report", folder)

    assert len(images) == 1
    assert images[0].is_placeholder is True
    assert images[0].relevance_score >= 0.7
    assert images[0].placement == "cover"
    assert images[0].path.read_bytes().startswith(b"\x89PNG")


def test_image_selection_policy_filters_low_value_duplicates(tmp_path):
    image_path = tmp_path / "image.png"
    image_path.write_bytes(b"\x89PNG\r\n\x1a\n")
    candidates = [
        ImageAsset(image_path, "source", "Useful image", "attr", "relevant", relevance_score=0.9),
        ImageAsset(image_path, "source", "Useful image", "attr", "duplicate", relevance_score=0.85),
        ImageAsset(image_path, "source", "Decorative", "attr", "low value", relevance_score=0.3),
    ]

    selected = ImageSelectionPolicy().select(candidates)

    assert len(selected) == 1
    assert selected[0].caption == "Useful image"
    assert selected[0].placement == "cover"


def test_image_pipeline_omits_untrusted_generic_placeholder(tmp_path):
    manager = ReportAssetManager(tmp_path / "data")
    folder = manager.create_report_folder("Abstract Topic")
    pipeline = ImageAssetPipeline(manager)

    images = pipeline.gather("Abstract Topic", "general_topic_report", folder)

    assert images == []


def test_table_builder_specs_for_porsche_gt3_rs():
    table = TableBuilder().specifications("Porsche 911 GT3 RS")

    assert table is not None
    assert table.title == "Performance / Specifications"
    assert any("518 hp" in cell for row in table.rows for cell in row)


def test_docx_export_embeds_images_tables_and_charts(tmp_path):
    generator, desktop = make_report_generator(tmp_path)

    result = generator.create_report("Porsche 911 GT3 RS", file_type="docx", location="desktop")

    assert result.success is True
    assert result.details["file_type"] == "docx"
    with zipfile.ZipFile(result.details["path"]) as docx:
        names = docx.namelist()
        document_xml = docx.read("word/document.xml").decode("utf-8")
    assert "word/document.xml" in names
    assert "word/styles.xml" in names
    assert any(name.startswith("word/media/") for name in names)
    assert "<w:tbl>" in document_xml
    assert "Porsche 911 GT3 RS" in document_xml
    assert "Performance, Positioning, and Design Analysis" in document_xml
    assert "Analyst View" in document_xml
    assert result.details["path"].startswith(str(desktop))


def test_rich_report_content_feels_analyst_oriented(tmp_path):
    generator, _desktop = make_report_generator(tmp_path)
    request = generator.prepare_request("Porsche 911 GT3 RS", "md", "jarvis")

    report = generator.build_report(request)
    markdown = generator.exporter.render_markdown(report)

    assert report.title == "Porsche 911 GT3 RS: Performance, Positioning, and Design Analysis"
    assert "analyst brief" in report.executive_summary
    assert "Market Position" in markdown
    assert "Statistics and Data" in markdown
    assert "Analyst View" in markdown
    assert len(report.charts) == 2
    assert len(report.tables) == 4
    assert "Low-confidence or subjective values stay table-only" in markdown


def test_generic_report_omits_low_value_placeholder_images(tmp_path):
    generator, _desktop = make_report_generator(tmp_path)
    report = generator.build_report(generator.prepare_request("Abstract Research Topic", "md", "desktop"))

    assert report.report_type == "general_topic_report"
    assert report.images == []


def test_statistics_extractor_prefers_tables_for_sparse_numeric_data():
    enrichment = StatisticsExtractor().enrich(
        "Sample topic",
        ["Model Alpha has about 120 units and Model Beta has approximately 130 units."],
    )

    assert enrichment.statistics
    assert enrichment.fact_table is not None
    assert enrichment.comparison_table is not None
    assert enrichment.chart_definitions == []
    assert enrichment.charts_allowed is False
    assert "Charts were withheld" in enrichment.confidence_note


def test_statistics_extractor_creates_chart_dataset_for_confident_grouped_data():
    enrichment = StatisticsExtractor().enrich(
        "Quarterly sales",
        [
            "Q1 sales 100 units.",
            "Q2 sales 140 units.",
            "Q3 sales 160 units.",
            "Q4 sales 190 units.",
        ],
    )

    assert enrichment.charts_allowed is True
    assert len(enrichment.chart_definitions) == 1
    assert enrichment.chart_definitions[0].chart_type == "bar"


def test_report_with_weak_numeric_data_adds_statistics_section_without_charts(tmp_path):
    class SparseProvider:
        def gather(self, topic, template):
            return ResearchBundle(
                topic=topic,
                template=template,
                sources=["fake"],
                notes=["Prototype A produced about 12 units and Prototype B produced approximately 14 units."],
            )

    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    writer = SafeFileWriter(SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home))
    generator = ReportGenerator(writer, research_provider=SparseProvider())

    report = generator.build_report(generator.prepare_request("Prototype comparison", "md", "desktop"))
    markdown = generator.exporter.render_markdown(report)

    assert "Statistics and Data" in markdown
    assert "Charts were intentionally omitted" in markdown
    assert len(report.charts) == 0
    assert any(table.title == "Statistics and Data" for table in report.tables)


def test_pdf_export_falls_back_to_docx_when_pdf_backend_unavailable(tmp_path, monkeypatch):
    generator, _desktop = make_report_generator(tmp_path)

    def fail_pdf(report, location):
        raise RuntimeError("forced pdf failure")

    monkeypatch.setattr(generator.exporter, "_export_pdf", fail_pdf)
    result = generator.create_report("Porsche 911 GT3 RS", file_type="pdf", location="desktop")

    assert result.success is True
    assert result.details["requested_file_type"] == "pdf"
    assert result.details["file_type"] == "docx"
    assert result.details["fallback_used"] == "true"
    assert result.details["path"].endswith(".docx")


def test_docx_export_falls_back_to_markdown_if_assets_are_missing(tmp_path):
    generator, _desktop = make_report_generator(tmp_path)
    report = generator.build_report(generator.prepare_request("Porsche 911 GT3 RS", "docx", "desktop"))
    generator.exporter._write_docx = lambda path, report: (_ for _ in ()).throw(RuntimeError("forced docx failure"))

    export = generator.exporter._export_docx_with_fallback(report, "desktop")

    assert export.success is True
    assert export.actual_format == "md"
    assert export.fallback_used is True


def test_pdf_export_creates_valid_pdf_without_external_backend(tmp_path, monkeypatch):
    generator, _desktop = make_report_generator(tmp_path)
    monkeypatch.setattr(generator.exporter, "_export_pdf", generator.exporter._export_basic_pdf)

    result = generator.create_report("Porsche 911 GT3 RS", file_type="pdf", location="desktop")

    assert result.success is True
    assert result.details["file_type"] == "pdf"
    assert result.details["path"].endswith(".pdf")
    with open(result.details["path"], "rb") as file:
        assert file.read(8).startswith(b"%PDF")


def test_rich_report_uses_safe_output_directory(tmp_path):
    generator, _desktop = make_report_generator(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()

    result = generator.create_report("Porsche 911 GT3 RS", file_type="md", location=str(outside))

    assert result.success is True
    assert "/outside/" not in result.details["path"]
