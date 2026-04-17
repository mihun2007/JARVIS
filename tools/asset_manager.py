"""Report-specific asset folder management."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from tools.file_writer import sanitize_filename


@dataclass(frozen=True)
class ReportAssetManager:
    """Create isolated asset folders for generated report files."""

    data_dir: Path

    def create_report_folder(self, topic: str) -> Path:
        base = self.data_dir / "report_assets"
        base.mkdir(parents=True, exist_ok=True)
        stem = sanitize_filename(topic) or "Report"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        folder = base / f"{stem}_{stamp}"
        folder.mkdir(parents=True, exist_ok=False)
        return folder

    def asset_path(self, folder: Path, filename: str, extension: str) -> Path:
        safe_name = sanitize_filename(filename)
        ext = extension if extension.startswith(".") else f".{extension}"
        path = (folder / f"{safe_name}{ext.lower()}").resolve()
        if path.parent != folder.resolve():
            raise ValueError("Unsafe report asset path rejected.")
        return path
