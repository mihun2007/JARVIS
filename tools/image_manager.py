"""Local image asset helpers for rich reports.

The first version creates clean placeholder PNGs. The interface is intentionally
small so web image search, curated assets, or user-provided images can replace
this provider later without touching report composition.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

from tools.asset_manager import ReportAssetManager
from tools.report_models import ImageAsset


def write_png(path: Path, width: int, height: int, pixels: list[tuple[int, int, int]]) -> None:
    """Write an RGB PNG using only the standard library."""

    if len(pixels) != width * height:
        raise ValueError("Pixel buffer does not match image dimensions.")

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw_rows = []
    for y in range(height):
        row = bytearray([0])
        for r, g, b in pixels[y * width : (y + 1) * width]:
            row.extend((r, g, b))
        raw_rows.append(bytes(row))

    data = b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)),
            chunk(b"IDAT", zlib.compress(b"".join(raw_rows), 9)),
            chunk(b"IEND", b""),
        ]
    )
    with path.open("xb") as file:
        file.write(data)


class ImageAssetPipeline:
    """Gather or generate report images."""

    def __init__(self, asset_manager: ReportAssetManager) -> None:
        self.asset_manager = asset_manager

    def gather(self, topic: str, report_type: str, folder: Path) -> list[ImageAsset]:
        if not self._has_informational_placeholder(topic, report_type):
            return []

        path = self.asset_manager.asset_path(folder, f"{topic}_cover", ".png")
        self._write_placeholder(path, topic, accent=(30, 160, 190))
        candidates = [
            ImageAsset(
                path=path,
                source="local placeholder image pipeline",
                caption=f"{topic} visual briefing cover. Replace with a verified image source when live image retrieval is connected.",
                attribution="Attribution placeholder for future verified image source.",
                relevance=f"High-level visual context for {report_type}.",
                relevance_score=0.72,
                placement="cover",
                section_hint="Executive Summary",
                is_placeholder=True,
            )
        ]
        return ImageSelectionPolicy().select(candidates)

    def _has_informational_placeholder(self, topic: str, report_type: str) -> bool:
        normalized = topic.lower()
        if report_type == "car_report":
            return any(term in normalized for term in {"porsche", "ferrari", "lamborghini", "bmw", "mercedes", "audi", "car", "vehicle"})
        if report_type in {"product_report", "company_report"}:
            return len(topic.strip()) >= 3
        return False

    def _write_placeholder(
        self,
        path: Path,
        topic: str,
        accent: tuple[int, int, int],
        width: int = 800,
        height: int = 450,
    ) -> None:
        pixels: list[tuple[int, int, int]] = []
        for y in range(height):
            for x in range(width):
                gradient = int(28 + (x / max(width - 1, 1)) * 46)
                glow = int(max(0, 80 - abs(y - height * 0.42) / 3))
                r = min(255, 8 + gradient + glow // 5)
                g = min(255, 22 + gradient + glow // 2)
                b = min(255, 28 + gradient + glow)
                if (x // 48 + y // 48) % 2 == 0:
                    r = min(255, r + accent[0] // 14)
                    g = min(255, g + accent[1] // 14)
                    b = min(255, b + accent[2] // 14)
                pixels.append((r, g, b))

        # Add simple title bars that survive even without font rendering.
        for y in range(height // 2 - 18, height // 2 + 18):
            for x in range(width // 7, width - width // 7):
                index = y * width + x
                pixels[index] = (
                    min(255, accent[0] + 40),
                    min(255, accent[1] + 40),
                    min(255, accent[2] + 40),
                )
        write_png(path, width, height, pixels)


class ImageSelectionPolicy:
    """Select images that add information rather than decoration."""

    def __init__(self, minimum_relevance: float = 0.65, max_images: int = 3) -> None:
        self.minimum_relevance = minimum_relevance
        self.max_images = max_images

    def select(self, candidates: list[ImageAsset]) -> list[ImageAsset]:
        selected: list[ImageAsset] = []
        seen = set()
        for image in sorted(candidates, key=lambda item: item.relevance_score, reverse=True):
            key = self._dedupe_key(image)
            if key in seen:
                continue
            if not self._is_useful(image):
                continue
            seen.add(key)
            selected.append(image)
            if len(selected) >= self.max_images:
                break
        return self._assign_cover(selected)

    def _is_useful(self, image: ImageAsset) -> bool:
        if image.relevance_score < self.minimum_relevance:
            return False
        if not image.caption.strip():
            return False
        if not image.path.exists():
            return False
        if image.is_placeholder and image.relevance_score < 0.7:
            return False
        return True

    def _dedupe_key(self, image: ImageAsset) -> tuple[str, str]:
        return (str(image.path.resolve()), image.caption.strip().lower())

    def _assign_cover(self, images: list[ImageAsset]) -> list[ImageAsset]:
        if not images:
            return []
        cover_index = next((index for index, image in enumerate(images) if image.placement == "cover"), 0)
        ordered = [images[cover_index], *images[:cover_index], *images[cover_index + 1 :]]
        return [
            ImageAsset(
                path=image.path,
                source=image.source,
                caption=image.caption,
                attribution=image.attribution,
                relevance=image.relevance,
                relevance_score=image.relevance_score,
                placement="cover" if index == 0 else "inline",
                section_hint=image.section_hint,
                is_placeholder=image.is_placeholder,
            )
            for index, image in enumerate(ordered)
        ]
