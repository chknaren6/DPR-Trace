"""Deterministic adapters for the supplied NH-753B sample PDFs.

This adapter is intentionally narrow: it reads the known tables in the sample
Main Report and Schedule B. It is not presented as a general DPR parser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

import fitz

from dpr_trace.models import Evidence, ExtractionQuality, SourceFile
from dpr_trace.normalization import normalize_chainage


DocumentRole = Literal["main_report", "schedule_b"]
StructureKind = Literal["flyover", "lvup"]

_ROW_START = re.compile(r"(?:^|\s)(\d{1,2})\s*\.?\s+(\d{1,3}\s*\+\s*\d{1,3})(?=\s|$)")
_SPAN = re.compile(r"\d{1,2}\s*x\s*\d{1,3}(?:\s*\+\s*\d{1,2}\s*x\s*\d{1,3})*")


@dataclass(frozen=True)
class StructureRow:
    """A table row with chainage evidence and independent identity attributes."""

    record_id: str
    structure_type: str
    span_arrangement: str
    sequence_number: int
    evidence: Evidence

    def identity(self) -> dict[str, str | int]:
        return {
            "structure_type": self.structure_type,
            "span_arrangement": self.span_arrangement,
            "sequence_number": self.sequence_number,
        }


@dataclass(frozen=True)
class TableExtraction:
    document_role: DocumentRole
    structure_kind: StructureKind
    table_reference: str
    rows: tuple[StructureRow, ...]
    pages_read: tuple[int, ...]


_TABLE_CONFIG: dict[tuple[DocumentRole, StructureKind], tuple[str, tuple[int, ...], frozenset[str]]]= {
    ("main_report", "flyover"): (
        "Main Report Table 6-9 Proposed Flyover",
        (33,),
        frozenset({"9x30", "4x30+4x35+4x30"}),
    ),
    ("schedule_b", "flyover"): (
        "Schedule B §2.9.8 Flyovers",
        (14,),
        frozenset({"9x30", "4x30+4x35+4x30"}),
    ),
    ("main_report", "lvup"): (
        "Main Report Table 6-11 Proposed LVUP Locations",
        (33, 34),
        frozenset({"1x12"}),
    ),
    ("schedule_b", "lvup"): (
        "Schedule B §2.9.3 Light Vehicle Underpasses (LVUP)",
        (12,),
        frozenset({"1x12"}),
    ),
}


def extract_nh753b_table(
    source_file: SourceFile,
    content: bytes,
    document_role: DocumentRole,
    structure_kind: StructureKind,
) -> TableExtraction:
    """Extract chainage rows from one named NH-753B table.

    Page numbers are 1-based PDF page numbers, not printed footer numbers.
    Chainage is retained verbatim as evidence and normalized to metres.
    """
    table_reference, pages, expected_arrangements = _TABLE_CONFIG[(document_role, structure_kind)]
    with fitz.open(stream=content, filetype="pdf") as document:
        if any(page < 1 or page > document.page_count for page in pages):
            raise ValueError(
                f"{table_reference} expects PDF page(s) {pages}; "
                f"{source_file.file_name} has {document.page_count} page(s)."
            )

        records: list[StructureRow] = []
        for page_number in pages:
            page = document[page_number - 1]
            for line_text, bbox in _text_lines(page):
                row = _parse_table_row(
                    source_file=source_file,
                    page_number=page_number,
                    table_reference=table_reference,
                    line_text=line_text,
                    bbox=bbox,
                    structure_kind=structure_kind,
                    expected_arrangements=expected_arrangements,
                )
                if row is not None:
                    records.append(row)

    # Repeated page extraction or a repeated PDF text layer must not duplicate evidence.
    unique: dict[str, StructureRow] = {row.record_id: row for row in records}
    ordered = tuple(sorted(unique.values(), key=lambda row: (row.evidence.page, row.sequence_number)))
    return TableExtraction(
        document_role=document_role,
        structure_kind=structure_kind,
        table_reference=table_reference,
        rows=ordered,
        pages_read=pages,
    )


def _text_lines(page: fitz.Page) -> list[tuple[str, tuple[float, float, float, float]]]:
    # PDF table cells are often separate text blocks. Cluster words by their
    # visual baseline so sequence, chainage and span cells form one row string.
    words = sorted(page.get_text("words", sort=True), key=lambda word: (word[1], word[0]))
    clusters: list[dict[str, object]] = []
    baseline_tolerance = 2.5
    for word in words:
        x0, y0, x1, y1, token = word[:5]
        if not str(token).strip():
            continue
        if clusters and abs(float(clusters[-1]["baseline"]) - float(y0)) <= baseline_tolerance:
            clusters[-1]["words"].append((float(x0), float(y0), float(x1), float(y1), str(token)))
            previous = float(clusters[-1]["baseline"])
            count = len(clusters[-1]["words"])
            clusters[-1]["baseline"] = previous + (float(y0) - previous) / count
        else:
            clusters.append({
                "baseline": float(y0),
                "words": [(float(x0), float(y0), float(x1), float(y1), str(token))],
            })

    lines: list[tuple[str, tuple[float, float, float, float]]] = []
    for cluster in clusters:
        row_words = sorted(cluster["words"], key=lambda word: word[0])
        text = " ".join(word[4] for word in row_words).strip()
        if not text:
            continue
        bbox = (
            min(word[0] for word in row_words),
            min(word[1] for word in row_words),
            max(word[2] for word in row_words),
            max(word[3] for word in row_words),
        )
        lines.append((text, bbox))
    return lines


def _parse_table_row(
    source_file: SourceFile,
    page_number: int,
    table_reference: str,
    line_text: str,
    bbox: tuple[float, float, float, float],
    structure_kind: StructureKind,
    expected_arrangements: frozenset[str],
) -> StructureRow | None:
    row_match = _ROW_START.search(line_text)
    if row_match is None:
        return None

    raw_chainage = row_match.group(2).strip()
    try:
        normalized = normalize_chainage(raw_chainage)
    except ValueError:
        return None

    span_match = _SPAN.search(line_text[row_match.end():])
    if span_match is None:
        return None
    span_arrangement = re.sub(r"\s*([x+])\s*", r"\1", span_match.group(0)).lower()
    if span_arrangement not in expected_arrangements:
        return None

    sequence_number = int(row_match.group(1))
    table_name = "Table 6-9" if structure_kind == "flyover" else "Table 6-11"
    if table_reference.startswith("Schedule B"):
        table_name = "§2.9.8" if structure_kind == "flyover" else "§2.9.3"
    locator = f"{table_name}, row {sequence_number}"
    identity = f"{source_file.source_file_id}:{page_number}:{locator}:{raw_chainage}"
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
        extraction_method="PyMuPDF text-line parsing",
        extraction_quality=ExtractionQuality.HIGH,
        extraction_quality_reason=(
            "Digital text row; chainage and span arrangement parsed from the same line. "
            "Confirm the cited row in the page preview."
        ),
        bbox=bbox,
        crop_reference=f"pdf://{source_file.file_hash}#page={page_number}&bbox={','.join(f'{v:.2f}' for v in bbox)}",
        snippet_text=line_text,
    )
    structure_type = "Flyover" if structure_kind == "flyover" else "Light Vehicle Underpass"
    return StructureRow(
        record_id=f"row_{evidence_hash[:16]}",
        structure_type=structure_type,
        span_arrangement=span_arrangement,
        sequence_number=sequence_number,
        evidence=evidence,
    )
