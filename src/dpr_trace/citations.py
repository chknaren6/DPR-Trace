"""Validation helpers for evidence references before display or export."""

from dpr_trace.models import Evidence, SourceFile


def validate_evidence_reference(
    evidence: Evidence,
    source_file: SourceFile,
    page_width: float,
    page_height: float,
    page_text: str,
) -> tuple[str, ...]:
    """Return citation problems; an empty tuple means basic reference checks passed."""
    issues: list[str] = []
    if evidence.source_file_id != source_file.source_file_id:
        issues.append("SOURCE_FILE_ID_MISMATCH")
    if not 1 <= evidence.page <= source_file.page_count:
        issues.append("PAGE_OUT_OF_RANGE")
    if evidence.raw_value and evidence.raw_value not in page_text:
        issues.append("RAW_VALUE_NOT_FOUND_ON_PAGE")
    if evidence.bbox:
        x0, y0, x1, y1 = evidence.bbox
        if x0 < 0 or y0 < 0 or x1 > page_width or y1 > page_height:
            issues.append("BBOX_OUT_OF_PAGE_BOUNDS")
        if x1 <= x0 or y1 <= y0:
            issues.append("INVALID_BBOX")
    if evidence.row_bbox:
        x0, y0, x1, y1 = evidence.row_bbox
        if x0 < 0 or y0 < 0 or x1 > page_width or y1 > page_height:
            issues.append("ROW_BBOX_OUT_OF_PAGE_BOUNDS")
        if x1 <= x0 or y1 <= y0:
            issues.append("INVALID_ROW_BBOX")
    return tuple(issues)
