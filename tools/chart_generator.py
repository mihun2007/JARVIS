"""Generate local chart images for reports."""

from __future__ import annotations

import math
from pathlib import Path

from tools.asset_manager import ReportAssetManager
from tools.image_manager import write_png
from tools.report_models import ChartAsset, ChartDefinition


class ChartGenerator:
    """Render simple PNG charts without requiring network access."""

    def __init__(
        self,
        asset_manager: ReportAssetManager,
        min_confidence: float = 0.78,
        max_charts: int = 2,
        width: int = 720,
        height: int = 420,
    ) -> None:
        self.asset_manager = asset_manager
        self.min_confidence = min_confidence
        self.max_charts = max_charts
        self.width = width
        self.height = height

    def generate(self, definitions: list[ChartDefinition], folder: Path) -> list[ChartAsset]:
        charts = []
        for definition in definitions:
            if len(charts) >= self.max_charts:
                break
            if not self._is_chart_worthy(definition):
                continue
            path = self.asset_manager.asset_path(folder, definition.title, ".png")
            self._draw_chart(path, definition)
            charts.append(
                ChartAsset(
                    path=path,
                    title=definition.title,
                    chart_type=definition.chart_type,
                    legend=definition.labels,
                )
            )
        return charts

    def _is_chart_worthy(self, definition: ChartDefinition) -> bool:
        if definition.confidence < self.min_confidence:
            return False
        if not definition.labels or not definition.values:
            return False
        if len(definition.labels) != len(definition.values):
            return False
        if len(definition.values) < 3:
            return False
        if any(value < 0 for value in definition.values):
            return False
        if definition.chart_type.lower() == "pie":
            total = sum(definition.values)
            return definition.confidence >= 0.9 and 99 <= total <= 101
        return True

    def _draw_chart(self, path: Path, definition: ChartDefinition) -> None:
        if self._draw_with_matplotlib(path, definition):
            return
        chart_type = definition.chart_type.lower()
        if chart_type == "line":
            pixels = self._line_chart(definition)
        elif chart_type == "pie":
            pixels = self._pie_chart(definition)
        else:
            pixels = self._bar_chart(definition)
        write_png(path, self.width, self.height, pixels)

    def _draw_with_matplotlib(self, path: Path, definition: ChartDefinition) -> bool:
        try:
            import matplotlib

            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except Exception:
            return False

        try:
            fig, ax = plt.subplots(figsize=(self.width / 100, self.height / 100), dpi=100)
            chart_type = definition.chart_type.lower()
            if chart_type == "line":
                ax.plot(definition.labels, definition.values, marker="o", color="#1c91af")
            elif chart_type == "pie":
                ax.pie(definition.values, labels=definition.labels, autopct="%1.0f%%")
            else:
                ax.bar(definition.labels, definition.values, color="#1c91af")
            ax.set_title(definition.title)
            if chart_type != "pie" and definition.unit:
                ax.set_ylabel(definition.unit)
            fig.tight_layout()
            fig.savefig(path)
            plt.close(fig)
            return True
        except Exception:
            return False

    def _background(self, width: int | None = None, height: int | None = None) -> list[tuple[int, int, int]]:
        width = width or self.width
        height = height or self.height
        pixels = []
        for y in range(height):
            for x in range(width):
                shade = 245 - int((y / height) * 18)
                pixels.append((shade, shade + 2, min(255, shade + 6)))
        return pixels

    def _set_rect(
        self,
        pixels: list[tuple[int, int, int]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        color: tuple[int, int, int],
        width: int = 900,
        height: int = 520,
    ) -> None:
        for y in range(max(0, y1), min(height, y2)):
            for x in range(max(0, x1), min(width, x2)):
                pixels[y * width + x] = color

    def _bar_chart(self, definition: ChartDefinition) -> list[tuple[int, int, int]]:
        width, height = self.width, self.height
        pixels = self._background(width, height)
        values = [max(0.0, value) for value in definition.values]
        max_value = max(values) or 1
        left, bottom, top = 75, height - 55, 60
        self._set_rect(pixels, left, top, left + 4, bottom, (80, 90, 100), width, height)
        self._set_rect(pixels, left, bottom, width - 55, bottom + 4, (80, 90, 100), width, height)
        bar_width = max(28, int((width - 180) / max(len(values), 1)))
        gap = max(20, int(bar_width * 0.35))
        for index, value in enumerate(values):
            x1 = left + 45 + index * (bar_width + gap)
            x2 = x1 + bar_width
            bar_height = int((value / max_value) * (bottom - top - 25))
            self._set_rect(pixels, x1, bottom - bar_height, x2, bottom, (28, 145, 175), width, height)
            self._set_rect(pixels, x1, bottom - bar_height, x2, bottom - bar_height + 7, (20, 90, 115), width, height)
        return pixels

    def _line_chart(self, definition: ChartDefinition) -> list[tuple[int, int, int]]:
        width, height = self.width, self.height
        pixels = self._background(width, height)
        values = definition.values
        max_value = max(values) or 1
        min_value = min(values)
        spread = max(max_value - min_value, 1)
        points = []
        for index, value in enumerate(values):
            x = 75 + int(index * ((width - 150) / max(len(values) - 1, 1)))
            y = height - 65 - int(((value - min_value) / spread) * (height - 135))
            points.append((x, y))
        for start, end in zip(points, points[1:]):
            self._draw_line(pixels, start, end, (28, 145, 175), width, height)
        for x, y in points:
            self._set_rect(pixels, x - 6, y - 6, x + 7, y + 7, (20, 90, 115), width, height)
        return pixels

    def _draw_line(
        self,
        pixels: list[tuple[int, int, int]],
        start: tuple[int, int],
        end: tuple[int, int],
        color: tuple[int, int, int],
        width: int,
        height: int,
    ) -> None:
        x1, y1 = start
        x2, y2 = end
        steps = max(abs(x2 - x1), abs(y2 - y1), 1)
        for step in range(steps + 1):
            x = int(x1 + (x2 - x1) * step / steps)
            y = int(y1 + (y2 - y1) * step / steps)
            self._set_rect(pixels, x - 2, y - 2, x + 3, y + 3, color, width, height)

    def _pie_chart(self, definition: ChartDefinition) -> list[tuple[int, int, int]]:
        width, height = self.width, self.height
        pixels = self._background(width, height)
        total = sum(max(0.0, value) for value in definition.values) or 1
        colors = [(28, 145, 175), (55, 95, 150), (125, 160, 75), (190, 130, 55), (140, 95, 150)]
        center_x, center_y, radius = width // 2, height // 2, min(width, height) // 3
        angles = []
        current = 0.0
        for value in definition.values:
            next_angle = current + (max(0.0, value) / total) * math.tau
            angles.append((current, next_angle))
            current = next_angle
        for y in range(center_y - radius, center_y + radius):
            for x in range(center_x - radius, center_x + radius):
                dx, dy = x - center_x, y - center_y
                if dx * dx + dy * dy > radius * radius:
                    continue
                angle = math.atan2(dy, dx)
                if angle < 0:
                    angle += math.tau
                for index, (start, end) in enumerate(angles):
                    if start <= angle <= end:
                        pixels[y * width + x] = colors[index % len(colors)]
                        break
        return pixels
