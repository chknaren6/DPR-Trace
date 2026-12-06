"""R-BOQ-02: BOQ integrity — duplicate items and stated-total recalculation.

The hackathon brief calls out that duplicated items and arithmetic
inconsistencies in estimates often surface only at execution. This check
re-reads the configured worksheet, groups item rows on identical
(description, quantity, rate) signatures, and recalculates the stated
grand total from the extracted item amounts. It reports what the sheet
contains; it never edits or infers values.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from typing import Any
from uuid import uuid4

from openpyxl import load_workbook

from dpr_trace.adapters.excel_boq import BoqExtraction, _decimal_value
from dpr_trace.models import (
    CheckOutcome,
    CheckRun,
    CheckRunResult,
    Evidence,
    ExtractionQuality,
    Finding,
    ReviewStatus,
    SourceFile,
)
from dpr_trace.adapters.excel_boq import _number_format_places
from dpr_trace.provenance import sha256_bytes
from dpr_trace.rules.severity_policy import (
    STATED_TOTAL_MINOR_DELTA_CAP,
    boq_arithmetic_severity,
    stated_total_severity,
)


def _materiality_threshold(displayed_decimals: int | None) -> Decimal:
    """Half of the last displayed digit — the largest delta that can be pure
    display rounding. Unknown precision yields zero tolerance (any nonzero
    delta is reported)."""
    if displayed_decimals is None:
        return Decimal(0)
    return Decimal("0.5").scaleb(-displayed_decimals)


RULE_ID = "R-BOQ-02"
RULE_VERSION = "1.0.0"


@dataclass(frozen=True)
class BoqIntegrityOutcome:
    results: tuple[CheckRunResult, ...]
    findings: tuple[Finding, ...]
    evidence: tuple[Evidence, ...]


def assess_boq_integrity(
    run: CheckRun,
    extraction: BoqExtraction,
    boq_source: SourceFile,
    content: bytes,
    rule_config: dict[str, Any],
) -> BoqIntegrityOutcome:
    """Duplicate-signature scan plus stated-total recalculation."""
    rule_id = str(rule_config.get("rule_id", RULE_ID))
    rule_version = str(rule_config.get("version", RULE_VERSION))
    results: list[CheckRunResult] = []
    findings: list[Finding] = []
    evidence_records: list[Evidence] = []

    if not extraction.rows:
        results.append(_integrity_result(
            run, rule_id, rule_version, CheckOutcome.NOT_ASSESSED,
            f"BOQ integrity not assessed for worksheet {extraction.sheet_name}: no item rows.",
            (), {"worksheet": extraction.sheet_name},
            not_assessed_reason="NO_ITEM_ROWS",
        ))
        return BoqIntegrityOutcome(tuple(results), (), ())

    # --- Duplicate item signatures (description + quantity + rate) ---
    signature_groups: dict[tuple[str, Decimal | None, Decimal | None], list[Any]] = defaultdict(list)
    for row in extraction.rows:
        signature = (
            " ".join(row.description.casefold().split()),
            row.quantity,
            row.rate,
        )
        signature_groups[signature].append(row)
    duplicates = [group for group in signature_groups.values() if len(group) > 1]
    if duplicates:
        dup_evidence = tuple(
            item.evidence_id
            for group in duplicates
            for row in group
            for item in row.evidence
        )
        details = {
            "worksheet": extraction.sheet_name,
            "duplicate_groups": [
                {
                    "row_numbers": [row.row_number for row in group],
                    "description": group[0].description[:160],
                    "quantity": str(group[0].quantity),
                    "rate": str(group[0].rate),
                }
                for group in duplicates
            ],
        }
        result = _integrity_result(
            run, rule_id, rule_version, CheckOutcome.FINDING,
            (
                f"{len(duplicates)} duplicate item signature(s) on worksheet "
                f"{extraction.sheet_name}."
            ),
            dup_evidence, details,
        )
        results.append(result)
        findings.append(Finding(
            finding_id=f"finding_{uuid4().hex}",
            result_id=result.result_id,
            impact_type="Quantity-Cost",
            severity=boq_arithmetic_severity(),
            suggested_action=(
                "Confirm whether the repeated item rows are intended (for "
                "example separate leads or work fronts) or duplicated estimate "
                "entries inflating the total."
            ),
            review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
            match_basis={
                "match_status": "NOT_APPLICABLE",
                "basis": "Item rows sharing description, quantity and rate signatures.",
            },
        ))
    else:
        results.append(_integrity_result(
            run, rule_id, rule_version, CheckOutcome.PASS,
            (
                f"No duplicate item signatures across {len(extraction.rows)} "
                f"item rows on worksheet {extraction.sheet_name}."
            ),
            tuple(item.evidence_id for row in extraction.rows for item in row.evidence),
            {"worksheet": extraction.sheet_name, "item_rows": len(extraction.rows)},
        ))

    # --- Stated grand total recalculation ---
    labels = [
        str(label).strip().casefold()
        for label in rule_config.get("stated_total_labels", ["total"])
    ]
    stated: tuple[int, Any, Decimal | None] | None = None
    try:
        values = load_workbook(BytesIO(content), read_only=False, data_only=True)
    except Exception:
        values = None
    if values is None or extraction.sheet_name not in values.sheetnames:
        results.append(_integrity_result(
            run, rule_id, rule_version, CheckOutcome.NOT_ASSESSED,
            "Workbook could not be re-opened for stated-total verification.",
            (), {"worksheet": extraction.sheet_name},
            not_assessed_reason="WORKBOOK_REOPEN_FAILED",
        ))
        return BoqIntegrityOutcome(tuple(results), tuple(findings), ())
    sheet = values[extraction.sheet_name]
    for row_number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        texts = [
            str(value).strip().casefold()
            for value in row
            if isinstance(value, str)
        ]
        if not any(
            any(text == label or text.startswith(label + " ") for label in labels)
            for text in texts
        ):
            continue
        numerics = [
            (index, value)
            for index, value in enumerate(row)
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        ]
        if len(numerics) != 1:
            continue
        index, raw = numerics[0]
        cell = sheet.cell(row_number, index + 1)
        stated = (row_number, cell, _decimal_value(raw, cell.number_format))
        break

    if stated is None:
        results.append(_integrity_result(
            run, rule_id, rule_version, CheckOutcome.NOT_ASSESSED,
            (
                f"No unambiguous stated-total row matching {labels} found on "
                f"worksheet {extraction.sheet_name}."
            ),
            (), {"worksheet": extraction.sheet_name, "labels": labels},
            not_assessed_reason="STATED_TOTAL_ROW_NOT_FOUND",
        ))
        return BoqIntegrityOutcome(tuple(results), tuple(findings), ())

    row_number, cell, stated_total = stated
    computed = sum(
        (row.amount for row in extraction.rows if row.amount is not None),
        Decimal(0),
    )
    raw_value = str(cell.value)
    evidence = Evidence(
        evidence_id=f"ev_{sha256_bytes(f'{boq_source.file_hash}|{extraction.sheet_name}|{cell.coordinate}|{raw_value}'.encode())[:24]}",
        evidence_hash=sha256_bytes(raw_value.encode()),
        source_file_id=boq_source.source_file_id,
        page=0,
        locator=f"stated total row {row_number}",
        raw_value=raw_value,
        normalized_value=float(stated_total) if stated_total is not None else None,
        unit="INR",
        extraction_method="WORKBOOK_STATED_TOTAL",
        extraction_quality=ExtractionQuality.HIGH,
        extraction_quality_reason="Stated total cell read directly from the hash-verified workbook.",
        worksheet_name=extraction.sheet_name,
        cell_ref=cell.coordinate,
        formula_text=None,
    )
    evidence_records.append(evidence)
    details = {
        "worksheet": extraction.sheet_name,
        "stated_total_cell": cell.coordinate,
        "stated_total": str(stated_total),
        "computed_total": str(computed),
        "item_rows_summed": sum(1 for row in extraction.rows if row.amount is not None),
    }
    if stated_total is None:
        results.append(_integrity_result(
            run, rule_id, rule_version, CheckOutcome.NOT_ASSESSED,
            f"Stated total cell {cell.coordinate} could not be normalized.",
            (evidence.evidence_id,), details,
            not_assessed_reason="STATED_TOTAL_NORMALIZATION_FAILED",
        ))
    elif stated_total == computed:
        results.append(_integrity_result(
            run, rule_id, rule_version, CheckOutcome.PASS,
            (
                f"Stated total {cell.coordinate} = {stated_total} equals the "
                f"sum of {details['item_rows_summed']} item amounts."
            ),
            (evidence.evidence_id,) + tuple(
                item.evidence_id for row in extraction.rows for item in row.evidence
            ),
            details,
        ))
    else:
        delta = stated_total - computed
        abs_delta = abs(delta)
        displayed_decimals = _number_format_places(cell.number_format)
        threshold = _materiality_threshold(displayed_decimals)
        details["delta"] = str(delta)
        details["displayed_decimals"] = displayed_decimals
        details["materiality_threshold"] = str(threshold)
        details["minor_delta_cap"] = str(STATED_TOTAL_MINOR_DELTA_CAP)
        if abs_delta <= threshold:
            details["materiality_note"] = (
                f"Delta {abs_delta} is within half the last displayed digit "
                f"({threshold} at {displayed_decimals} decimals) — consistent "
                "with display rounding; no action."
            )
            results.append(_integrity_result(
                run, rule_id, rule_version, CheckOutcome.PASS,
                (
                    f"Stated total {cell.coordinate} = {stated_total} differs from "
                    f"the item-amount sum {computed} by {delta} — within displayed "
                    "precision, no action."
                ),
                (evidence.evidence_id,) + tuple(
                    item.evidence_id for row in extraction.rows for item in row.evidence
                ),
                details,
            ))
            return BoqIntegrityOutcome(
                tuple(results), tuple(findings), tuple(evidence_records)
            )
        severity = stated_total_severity(abs_delta)
        if severity == "Minor":
            details["materiality_note"] = (
                f"Delta {abs_delta} exceeds the displayed-precision bound "
                f"{threshold} but is at or below the minor-delta cap "
                f"{STATED_TOTAL_MINOR_DELTA_CAP} — a rounding-scale "
                "inconsistency the officer should confirm, not a cost error."
            )
        else:
            details["materiality_note"] = (
                f"Delta {abs_delta} exceeds both the displayed-precision bound "
                f"{threshold} and the minor-delta cap "
                f"{STATED_TOTAL_MINOR_DELTA_CAP} — the stated total is "
                "inconsistent with the item amounts."
            )
        result = _integrity_result(
            run, rule_id, rule_version, CheckOutcome.FINDING,
            (
                f"Stated total {cell.coordinate} = {stated_total} differs from "
                f"the sum of item amounts {computed} by {delta} "
                f"({severity.lower()} materiality)."
            ),
            (evidence.evidence_id,), details,
        )
        results.append(result)
        findings.append(Finding(
            finding_id=f"finding_{uuid4().hex}",
            result_id=result.result_id,
            impact_type="Quantity-Cost",
            severity=severity,
            suggested_action=(
                "Confirm whether the stated total cell carries carried-over "
                "rounding before treating it as an estimate error; if the delta "
                "is real, reconcile the stated grand total with the item rows."
            ),
            review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
            match_basis={
                "match_status": "NOT_APPLICABLE",
                "basis": "Stated total recalculated from extracted item amounts.",
            },
        ))
    return BoqIntegrityOutcome(
        tuple(results), tuple(findings), tuple(evidence_records)
    )


def _integrity_result(
    run: CheckRun,
    rule_id: str,
    rule_version: str,
    outcome: CheckOutcome,
    summary: str,
    evidence_ids: tuple[str, ...],
    details: dict[str, Any],
    not_assessed_reason: str | None = None,
) -> CheckRunResult:
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=rule_id,
        rule_id=rule_id,
        rule_version=rule_version,
        outcome=outcome,
        evidence_ids=evidence_ids,
        summary=summary,
        details=details,
        not_assessed_reason=not_assessed_reason,
    )
