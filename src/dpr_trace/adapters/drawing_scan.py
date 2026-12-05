"""Drawing/GAD visual scan — detection aid, not a verdict engine.

For drawing pages (GADs, TCS sheets, plan-and-profile plots) this module
renders the page, clusters embedded text-layer words into annotation
regions, classifies regions whose text looks like an engineering dimension
or chainage, and runs a contour pass over the remaining graphic area. The
output is an annotated image plus counts. It deliberately does NOT try to
read every dimension: unreadable or purely graphical regions are surfaced
for officer review instead of being guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import fitz

_DIMENSION_PATTERNS = (
    re.compile(r"\b\d+(?:\.\d+)?\s*(?:mm|cm|m|km|sqm|sq\.?\s?m|cum)\b", re.IGNORECASE),
    re.compile(r"\b\d{3,5}\b"),  # bare drawing dimensions in mm
    re.compile(r"\b\d{1,3}\s*\+\s*\d{1,3}\b"),  # km+mmm chainage format
    re.compile(r"\b\d+(?:\.\d+)?\s*%"),
    re.compile(r"\b\d+H\s*:\s*\d+V\b", re.IGNORECASE),
    re.compile(r"\b\d+(?:\.\d+)?\s*x\s*\d+(?:\.\d+)?\b"),
)


@dataclass(frozen=True)
class AnnotationRegion:
    region_id: str
    page: int
    bbox: tuple[float, float, float, float]
    kind: str  # 'dimension' | 'text' | 'graphic'
    text: str


@dataclass(frozen=True)
class DrawingScan:
    page_number: int
    image_png: bytes
    regions: tuple[AnnotationRegion, ...]
    stats: dict[str, Any] = field(default_factory=dict)


def scan_drawing_page(
    document: fitz.Document,
    page_number: int,
    dpi: int = 150,
    max_graphic_regions: int = 600,
) -> DrawingScan:
    """Scan one drawing page; returns an annotated render plus region counts."""
    page = document[page_number - 1]
    words = page.get_text("words")
    regions = _cluster_words(words, page_number)

    scale = dpi / 72.0
    pixmap = page.get_pixmap(dpi=dpi)
    try:
        import cv2  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415
    except ImportError:
        cv2 = None
        np = None

    if cv2 is not None and np is not None:
        image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
            pixmap.height, pixmap.width, pixmap.n
        ).copy()
        if pixmap.n == 4:
            image = cv2.cvtColor(image, cv2.COLOR_RGBA2RGB)
        elif pixmap.n == 1:
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
        text_boxes_scaled = [
            tuple(int(v * scale) for v in region.bbox)
            for region in regions
        ]
        for (x0, y0, x1, y1), region in zip(text_boxes_scaled, regions):
            color = (235, 145, 52) if region.kind == "dimension" else (60, 160, 60)
            cv2.rectangle(image, (x0, y0), (x1, y1), color, 1)

        graphic_regions = _detect_graphic_regions(
            cv2, np, image, text_boxes_scaled, page_number, scale,
            max_graphic_regions,
        )
        for region in graphic_regions:
            x0, y0, x1, y1 = (int(v * scale) for v in region.bbox)
            cv2.rectangle(image, (x0, y0), (x1, y1), (200, 60, 60), 1)
        regions = regions + tuple(graphic_regions)
        ok, encoded = cv2.imencode(".png", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
        image_png = encoded.tobytes() if ok else pixmap.tobytes("png")
    else:
        image_png = pixmap.tobytes("png")

    dimension_regions = [r for r in regions if r.kind == "dimension"]
    text_regions = [r for r in regions if r.kind in ("dimension", "text")]
    graphic = [r for r in regions if r.kind == "graphic"]
    stats = {
        "page": page_number,
        "annotation_regions": len(regions),
        "text_regions": len(text_regions),
        "dimension_annotations": len(dimension_regions),
        "graphic_regions_without_text": len(graphic),
        "word_count": len(words),
        "text_layer_present": bool(words),
        "dimension_strings": [
            {"text": r.text, "bbox": list(r.bbox)} for r in dimension_regions[:400]
        ],
    }
    return DrawingScan(
        page_number=page_number,
        image_png=image_png,
        regions=tuple(regions),
        stats=stats,
    )


def is_dimension_text(text: str) -> bool:
    return any(pattern.search(text) for pattern in _DIMENSION_PATTERNS)


def _cluster_words(
    words: list[tuple], page_number: int, pad: float = 4.0
) -> tuple[AnnotationRegion, ...]:
    """Union-find clustering of word boxes expanded by a small pad."""
    if not words:
        return ()
    n = len(words)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    cell = 24.0
    grid: dict[tuple[int, int], list[int]] = {}
    for index, word in enumerate(words):
        x0, y0, x1, y1 = word[:4]
        for gx in range(int((x0 - pad) // cell), int((x1 + pad) // cell) + 1):
            for gy in range(int((y0 - pad) // cell), int((y1 + pad) // cell) + 1):
                grid.setdefault((gx, gy), []).append(index)
    seen: set[tuple[int, int]] = set()
    for indexes in grid.values():
        for i in indexes:
            for j in indexes:
                if j <= i or (i, j) in seen:
                    continue
                seen.add((i, j))
                a, b = words[i], words[j]
                if (
                    a[0] - pad <= b[2] and b[0] - pad <= a[2]
                    and a[1] - pad <= b[3] and b[1] - pad <= a[3]
                ):
                    union(i, j)

    clusters: dict[int, list[int]] = {}
    for i in range(n):
        clusters.setdefault(find(i), []).append(i)

    regions = []
    for members in clusters.values():
        x0 = min(words[m][0] for m in members)
        y0 = min(words[m][1] for m in members)
        x1 = max(words[m][2] for m in members)
        y1 = max(words[m][3] for m in members)
        text = " ".join(words[m][4] for m in sorted(members, key=lambda m: (words[m][1], words[m][0])))
        kind = "dimension" if is_dimension_text(text) else "text"
        regions.append(AnnotationRegion(
            region_id=f"reg_{page_number}_{len(regions)}",
            page=page_number,
            bbox=(x0, y0, x1, y1),
            kind=kind,
            text=text[:300],
        ))
    return tuple(regions)


def _detect_graphic_regions(
    cv2: Any,
    np: Any,
    image: Any,
    text_boxes_scaled: list[tuple[int, int, int, int]],
    page_number: int,
    scale: float,
    max_regions: int,
) -> list[AnnotationRegion]:
    """Contour regions with no embedded text — the unreadable drawing area."""
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    mask = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 10
    )
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    mask = cv2.dilate(mask, kernel, iterations=2)
    for x0, y0, x1, y1 in text_boxes_scaled:
        cv2.rectangle(mask, (x0 - 6, y0 - 6), (x1 + 6, y1 + 6), 0, -1)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = 0.0002 * image.shape[0] * image.shape[1]
    boxes = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w * h >= min_area:
            boxes.append((x, y, x + w, y + h))
    boxes.sort(key=lambda b: b[0] * image.shape[1] + b[1])
    return [
        AnnotationRegion(
            region_id=f"greg_{page_number}_{index}",
            page=page_number,
            bbox=tuple(v / scale for v in box),
            kind="graphic",
            text="",
        )
        for index, box in enumerate(boxes[:max_regions])
    ]
