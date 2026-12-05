"""Manifest-scoped PDF table extraction with cell-level evidence geometry."""

from __future__ import annotations

import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

import fitz

from dpr_trace.models import Evidence, ExtractionQuality, SourceFile
from dpr_trace.normalization import normalize_chainage


_ROW_START = re.compile(
    r"(?:^|\s)(?P<sequence>\d{1,3})\s*\.?\s+"
    r"(?P<chainage>\d{1,3}\s*\+\s*\d{1,3})(?=\s|$)"
)
_SPAN_ARRANGEMENT = re.compile(
    r"\d{1,3}\s*x\s*\d{1,3}(?:\.\d+)?(?:\s*\+\s*\d{1,3}\s*x\s*\d{1,3}(?:\.\d+)?)*\s*\+?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TextLine:
    text: str
    bbox: tuple[float, float, float, float]
    token_spans: tuple[tuple[int, int, tuple[float, float, float, float]], ...]

    def bbox_for_text_span(
        self, start: int, end: int
    ) -> tuple[float, float, float, float] | None:
        boxes = [
            box for token_start, token_end, box in self.token_spans
            if token_start < end and token_end > start
        ]
        if not boxes:
            return None
        return (
            min(box[0] for box in boxes),
            min(box[1] for box in boxes),
            max(box[2] for box in boxes),
            max(box[3] for box in boxes),
        )


@dataclass(frozen=True)
class StructureRow:
    record_id: str
    table_id: str
    role: str
    attributes: dict[str, Any]
    evidence: Evidence

    @property
    def sequence_number(self) -> int | None:
        value = self.attributes.get("sequence_number")
        return int(value) if value is not None else None


@dataclass(frozen=True)
class TableExtraction:
    table_id: str
    role: str
    display_name: str
    rows: tuple[StructureRow, ...]
    pages_read: tuple[int, ...]
    warnings: tuple[str, ...]
    expect_declared_nil: bool = False


def discover_candidate_pages(content: bytes) -> list[dict[str, Any]]:
    """Suggest text-layer pages that may contain schedules; never changes scope."""
    candidates = []
    chainage_pattern = re.compile(r"\b\d{1,3}\s*\+\s*\d{1,3}\b")
    structural_terms = ("chainage", "structure", "span arrangement", "span")
    with fitz.open(stream=content, filetype="pdf") as document:
        for index, page in enumerate(document, start=1):
            text = page.get_text("text")
            normalized = text.casefold()
            chainage_mentions = len(chainage_pattern.findall(text))
            terms_found = [term for term in structural_terms if term in normalized]
            if chainage_mentions >= 2 or (chainage_mentions >= 1 and terms_found):
                candidates.append({
                    "page": index,
                    "chainage_mentions": chainage_mentions,
                    "structural_terms": terms_found,
                    "suggestion_reason": "Text layer contains chainage and/or structure indicators.",
                })
    return candidates


def extract_configured_table(
    source_file: SourceFile,
    content: bytes,
    table_spec: dict[str, Any],
) -> TableExtraction:
    """Extract chainage rows only from pages/segments declared in the scope manifest."""
    pages = tuple(int(spec["page"]) for spec in table_spec.get("pages", []))
    if not pages:
        raise ValueError(f"Table {table_spec.get('table_id')!r} has no page scope")

    rows: list[StructureRow] = []
    warnings: list[str] = []
    with fitz.open(stream=content, filetype="pdf") as document:
        for page_spec in table_spec["pages"]:
            page_number = int(page_spec["page"])
            if not 1 <= page_number <= document.page_count:
                warnings.append(f"PAGE_OUT_OF_RANGE:{page_number}")
                continue
            page_lines = _text_lines(document[page_number - 1])
            scoped_lines, segment_warnings = _select_page_segment(page_lines, page_spec)
            warnings.extend(f"PAGE_{page_number}:{warning}" for warning in segment_warnings)
            for line_index, line in enumerate(scoped_lines):
                tolerance = float(table_spec.get("row_continuation_tolerance_points", 14))
                preceding_lines = []
                for preceding in reversed(scoped_lines[:line_index]):
                    if _ROW_START.search(preceding.text):
                        break
                    vertical_gap = line.bbox[1] - preceding.bbox[1]
                    if vertical_gap < 0 or vertical_gap > tolerance:
                        break
                    preceding_lines.append(preceding)
                context_lines = list(reversed(preceding_lines)) + [line]
                for following in scoped_lines[line_index + 1:]:
                    if _ROW_START.search(following.text):
                        break
                    vertical_gap = following.bbox[1] - line.bbox[1]
                    if vertical_gap < 0 or vertical_gap > tolerance:
                        break
                    context_lines.append(following)
                row = _parse_table_row(
                    source_file=source_file,
                    page_number=page_number,
                    table_spec=table_spec,
                    line=line,
                    row_context_lines=tuple(context_lines),
                )
                if row is not None:
                    rows.append(row)

    unique = {row.record_id: row for row in rows}
    ordered = tuple(sorted(
        unique.values(),
        key=lambda row: (row.sequence_number is None, row.sequence_number or 0, row.evidence.page),
    ))
    if not ordered and not warnings:
        warnings.append("NO_CHAINAGE_ROWS_EXTRACTED")
    return TableExtraction(
        table_id=str(table_spec["table_id"]),
        role=str(table_spec["role"]),
        display_name=str(table_spec.get("display_name", table_spec["table_id"])),
        rows=ordered,
        pages_read=pages,
        warnings=tuple(warnings),
        expect_declared_nil=bool(table_spec.get("expect_declared_nil", False)),
    )


def _select_page_segment(
    lines: list[TextLine], page_spec: dict[str, Any]
) -> tuple[list[TextLine], tuple[str, ...]]:
    start_anchor = page_spec.get("start_after")
    stop_anchor = page_spec.get("stop_before")
    require_start = bool(page_spec.get("require_start", False))
    require_stop = bool(page_spec.get("require_stop", False))
    in_segment = not start_anchor
    found_start = not start_anchor
    found_stop = not stop_anchor
    selected: list[TextLine] = []

    for line in lines:
        normalized_line = _anchor_key(line.text)
        if not in_segment:
            if _anchor_key(str(start_anchor)) in normalized_line:
                found_start = True
                in_segment = True
            continue
        if stop_anchor and _anchor_key(str(stop_anchor)) in normalized_line:
            found_stop = True
            break
        selected.append(line)

    warnings = []
    if require_start and not found_start:
        warnings.append("START_ANCHOR_NOT_FOUND")
    if require_stop and not found_stop:
        warnings.append("STOP_ANCHOR_NOT_FOUND")
    if warnings:
        return [], tuple(warnings)
    return selected, ()


def _anchor_key(value: str) -> str:
    return "".join(character.lower() for character in value if character.isalnum())


def _parse_table_row(
    source_file: SourceFile,
    page_number: int,
    table_spec: dict[str, Any],
    line: TextLine,
    row_context_lines: tuple[TextLine, ...] = (),
) -> StructureRow | None:
    line_row_match = _ROW_START.search(line.text)
    if line_row_match is None:
        return None
    context_text = " ".join(item.text for item in (row_context_lines or (line,)))
    context_row_match = _ROW_START.search(context_text)
    if context_row_match is None:
        return None
    raw_chainage = line_row_match.group("chainage").strip()
    try:
        normalized = normalize_chainage(raw_chainage)
    except ValueError:
        return None

    cell_bbox = line.bbox_for_text_span(*line_row_match.span("chainage"))
    if cell_bbox is None:
        return None
    sequence_number = int(line_row_match.group("sequence"))
    table_id = str(table_spec["table_id"])
    row_id = str(sequence_number)
    locator = f"{table_spec.get('locator_label', table_id)}, row {row_id}"

    attributes: dict[str, Any] = {
        "structure_type": table_spec.get("structure_type"),
        "sequence_number": sequence_number,
        "chainage_m": normalized.metres,
    }
    span_parts = []
    for context_line in (row_context_lines or (line,)):
        span_match = _SPAN_ARRANGEMENT.search(context_line.text)
        if span_match:
            span_parts.append(re.sub(
                r"\s*([x+])\s*", r"\1", span_match.group(0)
            ).strip().lower())
    span_arrangement = ""
    for part in span_parts:
        if not span_arrangement or span_arrangement.endswith("+"):
            span_arrangement += part
        else:
            span_arrangement = part
    if span_arrangement:
        attributes["span_arrangement"] = span_arrangement

    identity = (
        f"{source_file.source_file_id}:{page_number}:{table_id}:{row_id}:{raw_chainage}"
    )
    evidence_hash = sha256(identity.encode("utf-8")).hexdigest()
    evidence = Evidence(
        evidence_id=f"ev_{evidence_hash}",
        evidence_hash=evidence_hash,
        source_file_id=source_file.source_file_id,
        page=page_number,
        locator=locator,
        raw_value=raw_chainage,
        normalized_value=normalized.metres,
        unit="m",
        extraction_method="PyMuPDF coordinate-grouped text",
        extraction_quality=ExtractionQuality.HIGH,
        extraction_quality_reason=(
            "Searchable text; chainage cell bbox was derived from the exact text span. "
            "The full row snippet and context bbox are retained for review."
        ),
        bbox=cell_bbox,
        crop_reference=(
            f"pdf://{source_file.file_hash}#page={page_number}"
            f"&cell={','.join(f'{v:.2f}' for v in cell_bbox)}"
        ),
        snippet_text=context_text,
        table_id=table_id,
        row_id=row_id,
        row_bbox=(
            min(item.bbox[0] for item in (row_context_lines or (line,))),
            min(item.bbox[1] for item in (row_context_lines or (line,))),
            max(item.bbox[2] for item in (row_context_lines or (line,))),
            max(item.bbox[3] for item in (row_context_lines or (line,))),
        ),
    )
    return StructureRow(
        record_id=f"row_{evidence_hash[:16]}",
        table_id=table_id,
        role=str(table_spec["role"]),
        attributes=attributes,
        evidence=evidence,
    )


def _text_lines(page: fitz.Page) -> list[TextLine]:
    """Group words on visual baselines, including words from separate table blocks."""
    words = sorted(page.get_text("words", sort=True), key=lambda word: (word[1], word[0]))
    clusters: list[dict[str, Any]] = []
    baseline_tolerance = 2.5
    for word in words:
        x0, y0, x1, y1, token = word[:5]
        token = str(token).strip()
        if not token:
            continue
        if clusters and abs(float(clusters[-1]["baseline"]) - float(y0)) <= baseline_tolerance:
            cluster = clusters[-1]
            cluster["words"].append((float(x0), float(y0), float(x1), float(y1), token))
            previous = float(cluster["baseline"])
            count = len(cluster["words"])
            cluster["baseline"] = previous + (float(y0) - previous) / count
        else:
            clusters.append({
                "baseline": float(y0),
                "words": [(float(x0), float(y0), float(x1), float(y1), token)],
            })

    lines: list[TextLine] = []
    for cluster in clusters:
        row_words = sorted(cluster["words"], key=lambda item: item[0])
        pieces = []
        token_spans = []
        cursor = 0
        for x0, y0, x1, y1, token in row_words:
            if pieces:
                pieces.append(" ")
                cursor += 1
            start = cursor
            pieces.append(token)
            cursor += len(token)
            token_spans.append((start, cursor, (x0, y0, x1, y1)))
        text = "".join(pieces).strip()
        if not text:
            continue
        bbox = (
            min(word[0] for word in row_words),
            min(word[1] for word in row_words),
            max(word[2] for word in row_words),
            max(word[3] for word in row_words),
        )
        lines.append(TextLine(text=text, bbox=bbox, token_spans=tuple(token_spans)))
    return lines
