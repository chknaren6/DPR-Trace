"""PDF inspection and page-span extraction with PyMuPDF coordinates."""

from io import BytesIO
from hashlib import sha256

import fitz
import pdfplumber

from dpr_trace.models import Evidence, ExtractionQuality, SourceFile
from dpr_trace.provenance import source_file_from_bytes


def inspect_pdf(file_name: str, content: bytes) -> SourceFile:
    with fitz.open(stream=content, filetype="pdf") as document:
        page_count = document.page_count
    return source_file_from_bytes(file_name, content, page_count)


def extract_page_spans(
    source_file: SourceFile,
    content: bytes,
    page_number: int,
) -> list[Evidence]:
    """Extract text spans and bounding boxes from one 1-based PDF page."""
    if not 1 <= page_number <= source_file.page_count:
        raise ValueError(f"Page must be between 1 and {source_file.page_count}")

    evidence: list[Evidence] = []
    with fitz.open(stream=content, filetype="pdf") as document:
        page = document[page_number - 1]
        page_dict = page.get_text("dict")
        for block_index, block in enumerate(page_dict.get("blocks", []), start=1):
            if block.get("type") != 0:
                continue
            for line_index, line in enumerate(block.get("lines", []), start=1):
                for span_index, span in enumerate(line.get("spans", []), start=1):
                    text = span.get("text", "").strip()
                    if not text:
                        continue
                    bbox = tuple(float(value) for value in span["bbox"])
                    evidence_key = f"{source_file.file_hash}:{page_number}:{bbox}:{text}"
                    evidence_id = sha256(evidence_key.encode("utf-8")).hexdigest()
                    evidence.append(
                        Evidence(
                            evidence_id=f"ev_{evidence_id}",
                            evidence_hash=evidence_id,
                            source_file_id=source_file.source_file_id,
                            page=page_number,
                            locator=f"text block {block_index}, line {line_index}, span {span_index}",
                            raw_value=text,
                            normalized_value=None,
                            unit=None,
                            extraction_method="PyMuPDF text span",
                            extraction_quality=ExtractionQuality.HIGH,
                            extraction_quality_reason="Text layer present; source row still requires visual confirmation.",
                            bbox=bbox,
                        )
                    )
    return evidence


def extract_table_candidates(content: bytes, page_number: int) -> list[dict[str, object]]:
    """Return pdfplumber table candidates with page-level bounding boxes."""
    with pdfplumber.open(BytesIO(content)) as pdf:
        if not 1 <= page_number <= len(pdf.pages):
            raise ValueError(f"Page must be between 1 and {len(pdf.pages)}")
        page = pdf.pages[page_number - 1]
        return [
            {
                "table_index": table_index,
                "bbox": tuple(float(value) for value in table.bbox),
                "rows": table.extract(),
            }
            for table_index, table in enumerate(page.find_tables(), start=1)
        ]


def render_page(content: bytes, page_number: int, scale: float = 1.5) -> bytes:
    with fitz.open(stream=content, filetype="pdf") as document:
        if not 1 <= page_number <= document.page_count:
            raise ValueError(f"Page must be between 1 and {document.page_count}")
        pixmap = document[page_number - 1].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        return pixmap.tobytes("png")


def render_evidence_crop(
    content: bytes,
    evidence: Evidence,
    padding: float = 8.0,
    scale: float = 2.0,
) -> bytes:
    """Render the row context and outline the precise cited cell bounding box."""
    if evidence.bbox is None:
        raise ValueError("Evidence has no page bounding box")
    with fitz.open(stream=content, filetype="pdf") as document:
        if not 1 <= evidence.page <= document.page_count:
            raise ValueError(f"Evidence page {evidence.page} is outside this PDF")
        page = document[evidence.page - 1]
        evidence_rect = fitz.Rect(evidence.bbox)
        context_rect = fitz.Rect(evidence.row_bbox or evidence.bbox)
        crop_rect = fitz.Rect(
            context_rect.x0 - padding,
            context_rect.y0 - padding,
            context_rect.x1 + padding,
            context_rect.y1 + padding,
        ) & page.rect
        page.draw_rect(evidence_rect, color=(0.82, 0.16, 0.13), width=1.2, overlay=True)
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(scale, scale),
            clip=crop_rect,
            alpha=False,
        )
        return pixmap.tobytes("png")
