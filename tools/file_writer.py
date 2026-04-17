"""Safe file creation helpers for JARVIS outputs."""

from __future__ import annotations

import json
import os
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from tools.result import ToolResult


SUPPORTED_EXTENSIONS = {".txt", ".md", ".docx", ".pdf", ".html"}


class FileWriterError(ValueError):
    """Raised when a requested file output is unsafe or invalid."""


@dataclass(frozen=True)
class SafeOutputResolver:
    """Resolve output paths without granting broad filesystem access."""

    data_dir: Path
    home_dir: Path = Path.home()

    def approved_directories(self) -> dict[str, Path]:
        output_dir = self.data_dir / "outputs"
        directories = {
            "desktop": self.home_dir / "Desktop",
            "documents": self.home_dir / "Documents",
            "jarvis": output_dir,
            "outputs": output_dir,
            "output": output_dir,
        }
        return directories

    def resolve_directory(self, location: str | None = None) -> Path:
        requested = self._normalize_location(location)
        directories = self.approved_directories()
        if requested in {"jarvis", "outputs", "output"}:
            directories["jarvis"].mkdir(parents=True, exist_ok=True)
            return directories["jarvis"].resolve()

        if requested in directories and self._is_usable_directory(directories[requested]):
            return directories[requested].resolve()

        desktop = directories["desktop"]
        if self._is_usable_directory(desktop):
            return desktop.resolve()

        fallback = directories["jarvis"]
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback.resolve()

    def safe_path(
        self,
        filename: str,
        extension: str,
        location: str | None = None,
    ) -> Path:
        extension = self._normalize_extension(extension)
        if extension not in SUPPORTED_EXTENSIONS:
            raise FileWriterError(f"Unsupported file type: {extension}")

        safe_name = sanitize_filename(filename)
        directory = self.resolve_directory(location)
        if not self._is_approved_directory(directory):
            raise FileWriterError("Output directory is not approved.")

        candidate = directory / f"{safe_name}{extension}"
        resolved = candidate.resolve()
        if resolved.parent != directory:
            raise FileWriterError("Unsafe output path rejected.")

        return self._unique_path(directory, safe_name, extension)

    def _unique_path(self, directory: Path, safe_name: str, extension: str) -> Path:
        first = directory / f"{safe_name}{extension}"
        if not first.exists():
            return first

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        for counter in range(1000):
            suffix = stamp if counter == 0 else f"{stamp}_{counter}"
            candidate = directory / f"{safe_name}_{suffix}{extension}"
            if not candidate.exists():
                return candidate
        raise FileWriterError("Could not find a free output filename.")

    def _is_approved_directory(self, directory: Path) -> bool:
        resolved = directory.resolve()
        approved = set()
        for path in self.approved_directories().values():
            if path.exists():
                approved.add(path.resolve())
        output_dir = (self.data_dir / "outputs").resolve()
        approved.add(output_dir)
        return resolved in approved

    def _is_usable_directory(self, path: Path) -> bool:
        return path.exists() and path.is_dir() and os.access(path, os.W_OK)

    def _normalize_location(self, location: str | None) -> str:
        value = " ".join((location or "desktop").strip().lower().split())
        aliases = {
            "desk": "desktop",
            "desktop": "desktop",
            "documents": "documents",
            "documente": "documents",
            "jarvis": "jarvis",
            "jarvis output": "jarvis",
            "jarvis outputs": "jarvis",
            "output": "jarvis",
            "outputs": "jarvis",
        }
        return aliases.get(value, "desktop")

    def _normalize_extension(self, extension: str) -> str:
        value = extension.strip().lower()
        if not value.startswith("."):
            value = f".{value}"
        return value


class SafeFileWriter:
    """Create text, Markdown, and docx files in approved output folders."""

    def __init__(
        self,
        resolver: SafeOutputResolver,
        log_path: Optional[Path] = None,
    ) -> None:
        self.resolver = resolver
        self.log_path = log_path or resolver.data_dir / "file_creations.jsonl"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def save_text_file(
        self,
        filename: str,
        content: str,
        location: str | None = None,
    ) -> ToolResult:
        return self._write_text(filename, content, ".txt", location)

    def save_markdown_file(
        self,
        filename: str,
        content: str,
        location: str | None = None,
    ) -> ToolResult:
        return self._write_text(filename, content, ".md", location)

    def save_docx_file(
        self,
        filename: str,
        content: str,
        location: str | None = None,
    ) -> ToolResult:
        try:
            path = self.resolver.safe_path(filename, ".docx", location)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._write_docx(path, content)
            self._log_creation(path, ".docx", True, filename=filename, location=location)
            return ToolResult(
                True,
                f"Saved DOCX file: {path}",
                {"path": str(path), "file_type": "docx", "location": str(path.parent)},
            )
        except Exception as exc:
            self._log_creation(None, ".docx", False, str(exc), filename=filename, location=location)
            return ToolResult(False, f"I could not save the DOCX file: {exc}")

    def _write_text(
        self,
        filename: str,
        content: str,
        extension: str,
        location: str | None,
    ) -> ToolResult:
        try:
            path = self.resolver.safe_path(filename, extension, location)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as file:
                file.write(content)
            self._log_creation(path, extension, True, filename=filename, location=location)
            label = "Markdown" if extension == ".md" else "text"
            return ToolResult(
                True,
                f"Saved {label} file: {path}",
                {"path": str(path), "file_type": extension[1:], "location": str(path.parent)},
            )
        except Exception as exc:
            self._log_creation(None, extension, False, str(exc), filename=filename, location=location)
            return ToolResult(False, f"I could not save the file: {exc}")

    def _write_docx(self, path: Path, content: str) -> None:
        paragraphs = [line.rstrip() for line in content.splitlines()]
        body = "\n".join(self._paragraph_xml(paragraph) for paragraph in paragraphs)
        document_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}<w:sectPr/></w:body>"
            "</w:document>"
        )
        content_types = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"
        )
        rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/>'
            "</Relationships>"
        )
        with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as docx:
            docx.writestr("[Content_Types].xml", content_types)
            docx.writestr("_rels/.rels", rels)
            docx.writestr("word/document.xml", document_xml)

    def _paragraph_xml(self, paragraph: str) -> str:
        if not paragraph:
            return "<w:p/>"
        return f"<w:p><w:r><w:t>{escape(paragraph)}</w:t></w:r></w:p>"

    def _log_creation(
        self,
        path: Optional[Path],
        extension: str,
        success: bool,
        error: str = "",
        filename: str = "",
        location: str | None = None,
    ) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "requested_filename": filename,
            "requested_location": location or "",
            "path": str(path) if path else "",
            "extension": extension,
            "success": success,
            "error": error,
        }
        with self.log_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, sort_keys=True) + "\n")


def sanitize_filename(value: str) -> str:
    """Return a filename stem with path traversal and unsafe characters removed."""

    text = Path(value or "JARVIS_Document").name
    text = text.rsplit(".", 1)[0]
    text = re.sub(r"[^A-Za-z0-9 _-]+", "", text)
    text = re.sub(r"\s+", "_", text.strip())
    text = re.sub(r"_+", "_", text).strip("._-")
    if not text:
        return "JARVIS_Document"
    return text[:80]
