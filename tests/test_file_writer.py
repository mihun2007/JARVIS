import zipfile

from tools.document_generator import DocumentGenerator, ResearchBundle
from tools.file_writer import SafeFileWriter, SafeOutputResolver, sanitize_filename


def test_filename_sanitization_prevents_path_traversal():
    assert sanitize_filename("../../Porsche Overview!") == "Porsche_Overview"
    assert sanitize_filename("///") == "JARVIS_Document"


def test_safe_path_resolves_desktop_output(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    resolver = SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home)

    path = resolver.safe_path("Porsche Overview", ".md", "desktop")

    assert path.parent == desktop.resolve()
    assert path.name == "Porsche_Overview.md"


def test_safe_path_falls_back_to_jarvis_output_when_desktop_missing(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    resolver = SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home)

    path = resolver.safe_path("Porsche Overview", ".md", "desktop")

    assert path.parent == (tmp_path / "data" / "outputs").resolve()


def test_safe_path_creates_jarvis_output_when_requested(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    resolver = SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home)

    path = resolver.safe_path("Porsche Overview", ".md", "jarvis")

    assert path.parent == (tmp_path / "data" / "outputs").resolve()
    assert path.parent.exists()


def test_safe_path_ignores_arbitrary_location_paths(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    resolver = SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home)

    path = resolver.safe_path("Porsche Overview", ".md", str(outside))

    assert path.parent == desktop.resolve()


def test_file_writer_appends_timestamp_on_duplicate(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    writer = SafeFileWriter(SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home))

    first = writer.save_markdown_file("Porsche Overview", "one", "desktop")
    second = writer.save_markdown_file("Porsche Overview", "two", "desktop")

    assert first.success is True
    assert second.success is True
    assert first.details["path"] != second.details["path"]
    assert (desktop / "Porsche_Overview.md").read_text(encoding="utf-8") == "one"


def test_docx_generation_creates_valid_package(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    writer = SafeFileWriter(SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home))

    result = writer.save_docx_file("Porsche Research", "# Porsche\n\nOverview", "desktop")

    assert result.success is True
    with zipfile.ZipFile(result.details["path"]) as docx:
        assert "word/document.xml" in docx.namelist()
        document_xml = docx.read("word/document.xml").decode("utf-8")
    assert "Porsche" in document_xml


def test_document_generator_creates_markdown_by_default(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    writer = SafeFileWriter(SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home))
    generator = DocumentGenerator(writer)

    result = generator.create_document("Porsche", location="desktop")

    assert result.success is True
    assert result.details["file_type"] == "md"
    assert result.details["path"].endswith(".md")


def test_document_generator_uses_car_product_template_for_porsche(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    writer = SafeFileWriter(SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home))
    generator = DocumentGenerator(writer)

    request = generator.prepare_request("Porsche", "md", "desktop")
    preview = generator.preview_document(request)

    assert request.template == "car_product"
    assert preview.success is True
    assert "Models / Types / Categories" in preview.message
    assert "Nu am salvat nimic" in preview.message


def test_document_generator_research_provider_is_pluggable(tmp_path):
    class FakeProvider:
        def gather(self, topic, template):
            return ResearchBundle(
                topic=topic,
                template=template,
                sources=["fake"],
                notes=["custom research"],
            )

    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    writer = SafeFileWriter(SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home))
    generator = DocumentGenerator(writer, research_provider=FakeProvider())

    content = generator.generate_content("Apple")

    assert "Apple Research Brief" in content
    assert "Brand Overview" in content
    assert "custom research" in content


def test_long_document_requires_confirmation_then_saves(tmp_path):
    home = tmp_path / "home"
    desktop = home / "Desktop"
    desktop.mkdir(parents=True)
    writer = SafeFileWriter(SafeOutputResolver(data_dir=tmp_path / "data", home_dir=home))
    generator = DocumentGenerator(writer, long_document_threshold=10)

    first = generator.create_document("Porsche", location="desktop")
    second = generator.create_document("Porsche", location="desktop", confirmed=True)

    assert first.requires_confirmation is True
    assert first.details["tool"] == "create_document"
    assert second.success is True
    assert second.details["path"].endswith(".md")
