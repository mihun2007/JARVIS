"""Export rich reports to Markdown, DOCX, or PDF with safe fallbacks."""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from tools.file_writer import SafeOutputResolver, sanitize_filename
from tools.report_models import ExportResult, FactTable, ReportDocument


class ReportExporter:
    """Export report models without broad filesystem permissions."""

    def __init__(self, resolver: SafeOutputResolver) -> None:
        self.resolver = resolver

    def export(self, report: ReportDocument, file_type: str, location: str) -> ExportResult:
        requested = self._normalize_file_type(file_type)
        if requested == "pdf":
            return self._export_pdf_with_fallback(report, location)
        if requested == "docx":
            return self._export_docx_with_fallback(report, location, requested_format="docx")
        return self._export_markdown(report, location, requested_format=requested)

    def _export_markdown(self, report: ReportDocument, location: str, requested_format: str = "md") -> ExportResult:
        extension = ".md" if requested_format != "txt" else ".txt"
        path = self.resolver.safe_path(self._filename(report), extension, location)
        content = self.render_markdown(report)
        with path.open("x", encoding="utf-8") as file:
            file.write(content)
        return ExportResult(True, path, requested_format, extension.removeprefix("."), f"Saved report: {path}")

    def _export_docx(
        self,
        report: ReportDocument,
        location: str,
        requested_format: str = "docx",
        fallback_used: bool = False,
    ) -> ExportResult:
        path = self.resolver.safe_path(self._filename(report), ".docx", location)
        self._write_docx(path, report)
        return ExportResult(True, path, requested_format, "docx", f"Saved report: {path}", fallback_used)

    def _export_docx_with_fallback(
        self,
        report: ReportDocument,
        location: str,
        requested_format: str = "docx",
        fallback_used: bool = False,
    ) -> ExportResult:
        try:
            return self._export_docx(report, location, requested_format, fallback_used)
        except Exception as exc:
            fallback = self._export_markdown(report, location, requested_format="md")
            return ExportResult(
                True,
                fallback.path,
                requested_format,
                "md",
                f"DOCX export failed ({exc}). Saved Markdown fallback: {fallback.path}",
                True,
            )

    def _export_pdf_with_fallback(self, report: ReportDocument, location: str) -> ExportResult:
        try:
            return self._export_pdf(report, location)
        except Exception as exc:
            fallback = self._export_docx_with_fallback(report, location, requested_format="pdf", fallback_used=True)
            return ExportResult(
                True,
                fallback.path,
                "pdf",
                fallback.actual_format,
                f"PDF export was unavailable ({exc}). Saved {fallback.actual_format.upper()} fallback: {fallback.path}",
                True,
            )

    def _export_pdf(self, report: ReportDocument, location: str) -> ExportResult:
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
        except Exception as exc:
            return self._export_basic_pdf(report, location, note=f"reportlab unavailable: {exc}")

        path = self.resolver.safe_path(self._filename(report), ".pdf", location)
        pdf = canvas.Canvas(str(path), pagesize=letter)
        width, height = letter
        y = height - 64
        pdf.setTitle(report.title)
        pdf.setFont("Helvetica-Bold", 18)
        pdf.drawString(72, y, report.title[:72])
        y -= 24
        pdf.setFont("Helvetica", 9)
        pdf.drawString(72, y, f"Topic: {report.topic} | Generated: {report.generated_date} | Type: {report.report_type.replace('_', ' ')}")
        y -= 28
        for line in self._plain_lines(report):
            if y < 72:
                pdf.showPage()
                y = height - 72
            if line.startswith("## "):
                pdf.setFont("Helvetica-Bold", 13)
                pdf.drawString(72, y, line[3:95])
                y -= 20
                pdf.setFont("Helvetica", 10)
            else:
                pdf.drawString(72, y, line[:98])
                y -= 15
        pdf.save()
        return ExportResult(True, path, "pdf", "pdf", f"Saved PDF report: {path}")

    def _export_basic_pdf(self, report: ReportDocument, location: str, note: str = "") -> ExportResult:
        """Write a compact text-first PDF without third-party dependencies."""

        path = self.resolver.safe_path(self._filename(report), ".pdf", location)
        lines = self._plain_lines(report)
        if note:
            lines.append(f"PDF renderer note: {note}")
        page_lines = [lines[index : index + 42] for index in range(0, len(lines), 42)] or [[]]
        page_objects: list[bytes] = []
        pages = []
        for page_index, page in enumerate(page_lines, start=1):
            content_object_id = 4 + (page_index - 1) * 2
            page_object_id = content_object_id + 1
            content = ["BT", "/F1 11 Tf", "72 760 Td", "14 TL"]
            for line in page:
                content.append(f"({self._pdf_escape(line[:96])}) Tj")
                content.append("T*")
            content.append("ET")
            stream = "\n".join(content).encode("latin-1", errors="replace")
            page_objects.append(
                b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream"
            )
            pages.append(page_object_id)
            page_objects.append(
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_object_id} 0 R >>"
                ).encode("ascii")
            )

        # Insert catalog, pages, and font as fixed objects before page objects.
        page_refs = " ".join(f"{page_id} 0 R" for page_id in pages)
        fixed_objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{page_refs}] /Count {len(pages)} >>".encode("ascii"),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]
        all_objects = fixed_objects + page_objects
        with path.open("xb") as file:
            file.write(b"%PDF-1.4\n")
            offsets = [0]
            for object_id, payload in enumerate(all_objects, start=1):
                offsets.append(file.tell())
                file.write(f"{object_id} 0 obj\n".encode("ascii"))
                file.write(payload)
                file.write(b"\nendobj\n")
            xref_start = file.tell()
            file.write(f"xref\n0 {len(all_objects) + 1}\n".encode("ascii"))
            file.write(b"0000000000 65535 f \n")
            for offset in offsets[1:]:
                file.write(f"{offset:010d} 00000 n \n".encode("ascii"))
            file.write(
                (
                    f"trailer\n<< /Size {len(all_objects) + 1} /Root 1 0 R >>\n"
                    f"startxref\n{xref_start}\n%%EOF\n"
                ).encode("ascii")
            )
        return ExportResult(True, path, "pdf", "pdf", f"Saved PDF report: {path}")

    def render_markdown(self, report: ReportDocument) -> str:
        parts = [
            f"# {report.title}",
            f"**Topic:** {report.topic}",
            f"**Generated:** {report.generated_date}",
            f"**Report type:** {report.report_type.replace('_', ' ')}",
            "## Executive Summary",
            report.executive_summary,
        ]
        if report.images:
            cover = self._cover_image(report)
            parts.append(f"![{cover.caption}]({cover.path})\n\n*{cover.caption}*")
        if report.statistics:
            parts.append("## Statistics")
            parts.extend(
                f"- **{stat.label}:** {stat.value} {stat.unit}".strip() + (f" - {stat.note}" if stat.note else "")
                for stat in report.statistics
            )
        if report.key_facts:
            parts.append(self._markdown_table(report.key_facts))
        for table in report.tables:
            parts.append(self._markdown_table(table))
        for section in report.sections:
            body = [f"## {section.title}", *section.paragraphs]
            body.extend(f"- {bullet}" for bullet in section.bullets)
            for image in self._inline_images_for_section(report, section.title):
                body.append(f"![{image.caption}]({image.path})\n\n*{image.caption}*")
            parts.append("\n\n".join(body))
        for chart in report.charts:
            parts.append(f"## {chart.title}\n![{chart.title}]({chart.path})\n\n*Chart type: {chart.chart_type}.*")
        placed_inline = self._placed_inline_paths(report)
        for image in report.images:
            if image.placement == "cover" or str(image.path) in placed_inline:
                continue
            parts.append(f"## Image\n![{image.caption}]({image.path})\n\n*{image.caption}*")
        parts.extend(["## Conclusion", report.conclusion, "## Sources", *[f"- {source}" for source in report.sources]])
        return "\n\n".join(parts) + "\n"

    def _markdown_table(self, table: FactTable) -> str:
        headers = " | ".join(table.headers)
        separator = " | ".join("---" for _ in table.headers)
        rows = [" | ".join(row) for row in table.rows]
        return f"## {table.title}\n\n{headers}\n{separator}\n" + "\n".join(rows)

    def _cover_image(self, report: ReportDocument):
        return next((image for image in report.images if image.placement == "cover"), report.images[0])

    def _inline_images_for_section(self, report: ReportDocument, section_title: str) -> list:
        normalized_title = section_title.strip().lower()
        return [
            image
            for image in report.images
            if image.placement == "inline"
            and image.section_hint.strip().lower() == normalized_title
        ]

    def _placed_inline_paths(self, report: ReportDocument) -> set[str]:
        return {
            str(image.path)
            for section in report.sections
            for image in self._inline_images_for_section(report, section.title)
        }

    def _write_docx(self, path: Path, report: ReportDocument) -> None:
        image_rels = []
        rel_index = 2
        for image in [*report.images, *report.charts]:
            if not image.path.exists():
                continue
            image_rels.append((f"rId{rel_index}", image.path))
            rel_index += 1

        body_parts = [
            self._paragraph(report.title, style="Title"),
            self._paragraph(f"{report.topic} | {report.generated_date} | {report.report_type.replace('_', ' ')}", style="Subtitle"),
            self._heading("Executive Summary", 1),
            self._paragraph(report.executive_summary, style="ExecutiveSummary"),
        ]
        rid_by_path = {str(path): rid for rid, path in image_rels}
        if report.images:
            cover = self._cover_image(report)
            if str(cover.path) in rid_by_path:
                body_parts.append(self._image_xml(rid_by_path[str(cover.path)], cover.caption))
                body_parts.append(self._paragraph(f"Figure 1. {cover.caption}", style="Caption"))
        if report.statistics:
            body_parts.append(self._heading("Statistics", 1))
            for stat in report.statistics:
                value = f"{stat.value} {stat.unit}".strip()
                body_parts.append(self._paragraph(f"{stat.label}: {value}. {stat.note}".strip(), style="StatBlock"))
        if report.key_facts:
            body_parts.extend([self._heading(report.key_facts.title, 1), self._table_xml(report.key_facts)])
        for table in report.tables:
            body_parts.extend([self._heading(table.title, 1), self._table_xml(table)])
        for section in report.sections:
            body_parts.append(self._heading(section.title, 1))
            body_parts.extend(self._paragraph(paragraph) for paragraph in section.paragraphs)
            body_parts.extend(self._paragraph(f"- {bullet}") for bullet in section.bullets)
            for image in self._inline_images_for_section(report, section.title):
                if str(image.path) in rid_by_path:
                    body_parts.append(self._image_xml(rid_by_path[str(image.path)], image.caption))
                    body_parts.append(self._paragraph(image.caption, style="Caption"))
        for chart in report.charts:
            body_parts.append(self._heading(chart.title, 1))
            if str(chart.path) in rid_by_path:
                body_parts.append(self._image_xml(rid_by_path[str(chart.path)], chart.title))
                body_parts.append(self._paragraph(f"{chart.title}. Chart type: {chart.chart_type}.", style="Caption"))
        placed_inline = self._placed_inline_paths(report)
        for image in report.images:
            if image.placement == "cover" or str(image.path) in placed_inline:
                continue
            body_parts.append(self._heading("Image", 1))
            if str(image.path) in rid_by_path:
                body_parts.append(self._image_xml(rid_by_path[str(image.path)], image.caption))
                body_parts.append(self._paragraph(image.caption, style="Caption"))
        body_parts.extend(
            [
                self._heading("Conclusion", 1),
                self._paragraph(report.conclusion),
                self._heading("Sources", 1),
                *[self._paragraph(f"- {source}") for source in report.sources],
            ]
        )

        document_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f"<w:body>{''.join(body_parts)}<w:sectPr/></w:body></w:document>"
        )
        content_types = self._content_types()
        rels = self._relationships(image_rels)
        with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as docx:
            docx.writestr("[Content_Types].xml", content_types)
            docx.writestr("_rels/.rels", self._root_rels())
            docx.writestr("word/_rels/document.xml.rels", rels)
            docx.writestr("word/document.xml", document_xml)
            docx.writestr("word/styles.xml", self._styles_xml())
            for rid, image_path in image_rels:
                docx.write(image_path, f"word/media/{image_path.name}")

    def _paragraph(self, text: str, style: str | None = None, italic: bool = False) -> str:
        style_xml = (
            f'<w:pPr><w:pStyle w:val="{style}"/><w:spacing w:after="140" w:line="276" w:lineRule="auto"/></w:pPr>'
            if style
            else '<w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr>'
        )
        italic_xml = "<w:i/>" if italic else ""
        return f"<w:p>{style_xml}<w:r><w:rPr>{italic_xml}</w:rPr><w:t>{escape(text)}</w:t></w:r></w:p>"

    def _heading(self, text: str, level: int) -> str:
        return self._paragraph(text, style=f"Heading{level}")

    def _table_xml(self, table: FactTable) -> str:
        rows = [table.headers, *table.rows]
        xml_rows = []
        for row_index, row in enumerate(rows):
            cells = "".join(self._table_cell(cell, header=row_index == 0) for cell in row)
            xml_rows.append(f"<w:tr>{cells}</w:tr>")
        return (
            '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
            '<w:tblBorders><w:top w:val="single" w:sz="4" w:color="D7DEE8"/>'
            '<w:left w:val="single" w:sz="4" w:color="D7DEE8"/>'
            '<w:bottom w:val="single" w:sz="4" w:color="D7DEE8"/>'
            '<w:right w:val="single" w:sz="4" w:color="D7DEE8"/>'
            '<w:insideH w:val="single" w:sz="4" w:color="D7DEE8"/>'
            '<w:insideV w:val="single" w:sz="4" w:color="D7DEE8"/></w:tblBorders></w:tblPr>'
            + "".join(xml_rows)
            + "</w:tbl>"
        )

    def _table_cell(self, text: str, header: bool = False) -> str:
        shade = '<w:shd w:fill="EAF4F8"/>' if header else ""
        bold = "<w:b/>" if header else ""
        return (
            f'<w:tc><w:tcPr>{shade}<w:tcMar><w:top w:w="80" w:type="dxa"/>'
            '<w:left w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
            '<w:right w:w="80" w:type="dxa"/></w:tcMar></w:tcPr>'
            f'<w:p><w:pPr><w:spacing w:after="60"/></w:pPr><w:r><w:rPr>{bold}</w:rPr>'
            f"<w:t>{escape(text)}</w:t></w:r></w:p></w:tc>"
        )

    def _image_xml(self, rid: str, caption: str) -> str:
        return (
            '<w:p><w:r><w:drawing><wp:inline>'
            '<wp:extent cx="5486400" cy="3086100"/>'
            f'<wp:docPr id="1" name="{escape(caption)}"/>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="report-image.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="5486400" cy="3086100"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
        )

    def _content_types(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            "</Types>"
        )

    def _root_rels(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>'
        )

    def _relationships(self, image_rels: list[tuple[str, Path]]) -> str:
        rels = [
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>'
        ]
        rels.extend(
            (
                f'<Relationship Id="{rid}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                f'Target="media/{escape(path.name)}"/>'
            )
            for rid, path in image_rels
        )
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(rels)
            + "</Relationships>"
        )

    def _plain_lines(self, report: ReportDocument) -> list[str]:
        lines = [report.title, f"Topic: {report.topic}", report.executive_summary]
        for section in report.sections:
            lines.append(f"## {section.title}")
            lines.extend(section.paragraphs)
            lines.extend(section.bullets)
        lines.extend(["Conclusion", report.conclusion])
        return lines

    def _styles_xml(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Aptos" w:hAnsi="Aptos"/>'
            '<w:sz w:val="22"/><w:color w:val="1F2933"/></w:rPr></w:rPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/>'
            '<w:rPr><w:b/><w:sz w:val="34"/><w:color w:val="0D3642"/></w:rPr>'
            '<w:pPr><w:spacing w:after="180"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/>'
            '<w:rPr><w:sz w:val="20"/><w:color w:val="4F6673"/></w:rPr>'
            '<w:pPr><w:spacing w:after="280"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
            '<w:rPr><w:b/><w:sz w:val="26"/><w:color w:val="0D3642"/></w:rPr>'
            '<w:pPr><w:spacing w:before="260" w:after="120"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="ExecutiveSummary"><w:name w:val="Executive Summary"/>'
            '<w:rPr><w:sz w:val="23"/><w:color w:val="172A33"/></w:rPr>'
            '<w:pPr><w:spacing w:after="220" w:line="300" w:lineRule="auto"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="Caption"/>'
            '<w:rPr><w:i/><w:sz w:val="18"/><w:color w:val="5E7380"/></w:rPr>'
            '<w:pPr><w:spacing w:after="180"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="StatBlock"><w:name w:val="Statistic Block"/>'
            '<w:rPr><w:b/><w:sz w:val="22"/><w:color w:val="10566B"/></w:rPr>'
            '<w:pPr><w:spacing w:before="80" w:after="80"/></w:pPr></w:style>'
            '</w:styles>'
        )

    def _pdf_escape(self, text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    def _filename(self, report: ReportDocument) -> str:
        suffix = "Rich_Report"
        return sanitize_filename(f"{report.topic}_{suffix}")

    def _normalize_file_type(self, file_type: str) -> str:
        value = (file_type or "docx").strip().lower().removeprefix(".")
        if value in {"pdf"}:
            return "pdf"
        if value in {"md", "markdown"}:
            return "md"
        if value in {"txt", "text"}:
            return "txt"
        return "docx"
