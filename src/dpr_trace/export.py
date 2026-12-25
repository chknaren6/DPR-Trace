"""Portable Review Package serialization."""

import json
from functools import lru_cache
from dataclasses import asdict, is_dataclass
from enum import Enum
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "dpr-trace-review-package-v1.0"


@lru_cache(maxsize=1)
def _review_package_schema() -> dict[str, Any]:
    schema_relative = Path("schemas") / "review_package_v1.json"
    candidates = (
        Path.cwd() / schema_relative,
        Path(__file__).resolve().parents[2] / schema_relative,
    )
    schema_path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if schema_path is None:
        raise ValueError(
            "Portable Review Package schema is missing; expected schemas/review_package_v1.json "
            "in the application or source root."
        )
    return json.loads(schema_path.read_text(encoding="utf-8"))


def validate_review_package(package: dict[str, Any]) -> None:
    """Fail closed when a package does not conform to the published JSON Schema."""
    from jsonschema import Draft202012Validator

    schema = _review_package_schema()
    errors = sorted(
        Draft202012Validator(schema).iter_errors(package),
        key=lambda error: (
            tuple(str(part) for part in error.absolute_path),
            error.message,
        ),
    )
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.absolute_path) or "$"
        raise ValueError(f"Review package schema validation failed at {location}: {first.message}")


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def build_review_package(
    project_reference: str | None,
    run: Any,
    source_files: list[Any],
    results: list[Any],
    findings: list[Any],
    evidence: list[Any],
    review_events: list[Any],
) -> dict[str, Any]:
    finding_records = _jsonable(findings)
    for finding in finding_records:
        finding["label"] = "Machine-generated for officer review"
    package = {
        "schema_version": SCHEMA_VERSION,
        "project_reference": project_reference,
        "run": _jsonable(run),
        "source_files": _jsonable(source_files),
        "check_results": _jsonable(results),
        "findings": finding_records,
        "evidence": _jsonable(evidence),
        "review_events": _jsonable(review_events),
    }
    validate_review_package(package)
    return package


def write_json_package(package: dict[str, Any], destination: str | Path) -> None:
    validate_review_package(package)
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_proof_pack(
    package: dict[str, Any],
    stats: dict[str, Any],
    *,
    assurance: dict[str, Any] | None = None,
    ledger: list[dict[str, Any]] | None = None,
) -> bytes:
    """ZIP: package JSON + canonical stats + counts sheet, all from the ledger.

    With the assurance view, the pack also carries the content seal, the
    hash-chained governance ledger and the engagement cockpit, so
    ``scripts/verify_seal.py`` can re-derive the Merkle root from
    ``review_package.json`` and replay the ledger offline.
    """
    import zipfile

    from dpr_trace.assurance.seal import content_seal

    counts_md = "\n".join(
        [
            "# Run counts — generated from the run ledger, not typed",
            "",
            f"- run_id: `{stats['run_id']}`",
            f"- real checks (values compared): {stats['real_checks']}",
            f"- coverage gaps (corpus absent, not checks): {stats['gap_count']}",
            f"- PASS: {stats['pass']}",
            f"- FINDING: {stats['finding']}",
            f"- NOT_ASSESSED (real checks): {stats['not_assessed']}",
            f"- findings: {stats['findings_total']}",
            f"- evidence records: {stats['evidence_records']}",
            f"- structure rows: {stats['structure_rows']}",
            f"- rows in compared segments: {stats['rows_in_compared_segments']}",
            f"- workbook cells: {stats['workbook_cells']}",
            f"- pair / table / workbook results: {stats['pair_results']} / "
            f"{stats['table_results']} / {stats['workbook_results']}",
            "",
            "Coverage gaps:",
            *(
                f"- {g['check_id']} — {g['reason']}"
                for g in stats["coverage_gaps"]
            ),
            "",
            f"profile: {json.dumps(stats['profile'])}",
        ]
    )
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "review_package.json",
            json.dumps(package, indent=2, ensure_ascii=False),
        )
        zf.writestr("run_stats.json", json.dumps(stats, indent=2, default=str))
        zf.writestr("counts.md", counts_md)
        seal = (assurance or {}).get("seal") or content_seal(package)
        zf.writestr("seal.json", json.dumps(seal, indent=2))
        if ledger is not None:
            zf.writestr("ledger.json", json.dumps(ledger, indent=2, ensure_ascii=False, default=str))
        if assurance is not None:
            view = {key: value for key, value in assurance.items() if key != "deviation"}
            zf.writestr("assurance.json", json.dumps(view, indent=2, ensure_ascii=False, default=str))
        zf.writestr("VERIFY.md", "\n".join([
            "# Verifying this proof pack",
            "",
            f"Content seal ({seal['algorithm']}): `{seal['root']}` over {seal['leaf_count']} records.",
            "",
            "    python scripts/verify_seal.py <this-file>.zip",
            "",
            "The verifier recomputes the Merkle root from review_package.json, compares it",
            "with seal.json, and replays every ledger entry from the genesis anchored to",
            "that root. Any edited record, reordered event or altered sign-off fails.",
        ]))
    return buffer.getvalue()


def _seal_root(package: dict[str, Any]) -> str:
    from dpr_trace.assurance.seal import content_seal

    try:
        return content_seal(package)["root"]
    except Exception:  # pragma: no cover - seal is best-effort in the legacy PDF
        return "unavailable"


def render_review_pdf(package: dict[str, Any]) -> bytes:
    """Render a portable human-readable report without embedding DPR page images."""
    validate_review_package(package)
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    buffer = BytesIO()
    page_size = landscape(A4)
    document = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=15 * mm,
        bottomMargin=17 * mm,
        title="DPR Trace Portable Review Package",
        author="DPR Trace Prototype",
    )
    base_styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DPRTraceTitle", parent=base_styles["Title"], fontName="Helvetica-Bold",
        fontSize=20, leading=24, alignment=TA_LEFT, textColor=colors.HexColor("#123047"),
    )
    section_style = ParagraphStyle(
        "DPRTraceSection", parent=base_styles["Heading2"], fontSize=12,
        leading=15, textColor=colors.HexColor("#123047"), spaceBefore=10, spaceAfter=5,
    )
    small_style = ParagraphStyle(
        "DPRTraceSmall", parent=base_styles["BodyText"], fontSize=8,
        leading=10, wordWrap="CJK",
    )
    body_style = ParagraphStyle(
        "DPRTraceBody", parent=base_styles["BodyText"], fontSize=9, leading=12,
    )

    def para(value: Any, style=body_style) -> Paragraph:
        safe = str(value).replace("→", "->").replace("—", "-").replace("–", "-")
        safe = safe.encode("cp1252", errors="replace").decode("cp1252")
        return Paragraph(escape(safe).replace("\n", "<br/>"), style)

    story = [
        Paragraph("DPR Trace — Portable Review Package", title_style),
        para("Machine-generated validation record. Officer review is required."),
        Spacer(1, 5),
    ]
    run = package.get("run", {})
    run_data = [
        [para("Run ID"), para(run.get("run_id", ""))],
        [para("Timestamp"), para(run.get("timestamp", ""))],
        [para("Rule pack"), para(run.get("rule_pack_version", ""))],
        [para("Severity policy"), para(run.get("severity_policy_version", ""))],
        [para("Project reference"), para(package.get("project_reference") or "Not supplied")],
        [para("Content seal (Merkle root)"), para(_seal_root(package))],
    ]
    story.append(Table(run_data, colWidths=[35 * mm, 230 * mm], style=TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EDF2F5")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5DC")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ])))

    sources = package.get("source_files", [])
    if sources:
        story.append(Paragraph("Source files", section_style))
        source_rows = [[para("File", small_style), para("Pages", small_style), para("SHA-256", small_style)]]
        source_rows.extend([
            [para(item.get("file_name", ""), small_style),
             para(item.get("page_count", ""), small_style),
             para(item.get("file_hash", ""), small_style)]
            for item in sources
        ])
        story.append(Table(source_rows, colWidths=[88 * mm, 16 * mm, 160 * mm], repeatRows=1,
                           style=TableStyle([
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDF2F5")),
                               ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5DC")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 5),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                               ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                           ])))

    results = package.get("check_results", [])
    outcome_counts = {name: 0 for name in ("PASS", "FINDING", "NOT_ASSESSED")}
    for result in results:
        outcome_counts[result.get("outcome", "NOT_ASSESSED")] = (
            outcome_counts.get(result.get("outcome", "NOT_ASSESSED"), 0) + 1
        )
    story.append(Paragraph("Run coverage", section_style))
    story.append(para("  |  ".join(f"{key}: {value}" for key, value in outcome_counts.items())))

    evidence_by_id = {
        item.get("evidence_id"): item for item in package.get("evidence", [])
    }
    result_by_id = {item.get("result_id"): item for item in results}
    story.append(Paragraph("Check results", section_style))
    result_rows = [[para("Rule", small_style), para("Outcome", small_style), para("Summary", small_style), para("Match / verdict", small_style)]]
    result_rows.extend([
        [para(f"{item.get('rule_id')} v{item.get('rule_version')}", small_style),
         para(item.get("outcome", ""), small_style),
         para(item.get("summary", ""), small_style),
         para(item.get("match_status") or item.get("verdict_status") or "—", small_style)]
        for item in results
    ])
    story.append(Table(result_rows, colWidths=[38 * mm, 30 * mm, 165 * mm, 34 * mm], repeatRows=1,
                       style=TableStyle([
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDF2F5")),
                           ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5DC")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 5),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                           ("TOPPADDING", (0, 0), (-1, -1), 4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                       ])))

    findings = package.get("findings", [])
    story.append(Paragraph(f"Findings ({len(findings)})", section_style))
    if not findings:
        story.append(para("No findings were generated in this run."))
    for finding in findings:
        result = result_by_id.get(finding.get("result_id"), {})
        heading = Paragraph(
            f"{escape(str(finding.get('finding_id', '')))} — "
            f"{escape(str(result.get('rule_id', '')))} — "
            f"{escape(str(finding.get('review_status', '')))}",
            base_styles["Heading3"],
        )
        details = [
            para(f"Impact: {finding.get('impact_type')} | Severity: {finding.get('severity')}"),
            para(f"Check: {result.get('summary', '')}"),
            para(f"Suggested action: {finding.get('suggested_action', '')}"),
            para(f"Match basis: {finding.get('match_basis', {})}", small_style),
        ]
        linked_evidence = [evidence_by_id.get(item_id, {}) for item_id in result.get("evidence_ids", [])]
        evidence_rows = [[
            para("Side", small_style),
            para("Source location", small_style),
            para("Extracted -> normalized", small_style),
            para("Source row text", small_style),
        ]]
        for index, evidence_item in enumerate(linked_evidence, start=1):
            if not evidence_item:
                continue
            source = next((
                item for item in sources
                if item.get("source_file_id") == evidence_item.get("source_file_id")
            ), {})
            if evidence_item.get("worksheet_name"):
                location = (
                    f"{source.get('file_name', evidence_item.get('source_file_id'))}, "
                    f"worksheet {evidence_item.get('worksheet_name')}, "
                    f"cell {evidence_item.get('cell_ref')}"
                )
            else:
                location = (
                    f"{source.get('file_name', evidence_item.get('source_file_id'))}, "
                    f"PDF p.{evidence_item.get('page')}, {evidence_item.get('locator')}"
                )
            value = (
                f"{evidence_item.get('raw_value')} → "
                f"{evidence_item.get('normalized_value')} {evidence_item.get('unit') or ''}"
            )
            evidence_rows.append([
                para(str(index), small_style),
                para(location, small_style),
                para(value, small_style),
                para(evidence_item.get("snippet_text") or "Not retained", small_style),
            ])
        details.append(Table(evidence_rows, colWidths=[14 * mm, 88 * mm, 68 * mm, 90 * mm], repeatRows=1,
                             style=TableStyle([
                                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDF2F5")),
                                 ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5DC")),
                                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 5),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                                 ("TOPPADDING", (0, 0), (-1, -1), 4),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                             ])))
        review_events = [
            event for event in package.get("review_events", [])
            if event.get("finding_id") == finding.get("finding_id")
        ]
        for event in review_events:
            details.append(para(
                f"Review event: {event.get('decision')} — {event.get('reason')} "
                f"({event.get('timestamp')})", small_style
            ))
        story.append(KeepTogether([heading, *details, Spacer(1, 4)]))

    def draw_footer(canvas, _document) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#60717D"))
        canvas.drawString(14 * mm, 9 * mm, "Machine-generated for officer review; verify cited source evidence.")
        canvas.drawRightString(page_size[0] - 14 * mm, 9 * mm, f"Page {_document.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()
