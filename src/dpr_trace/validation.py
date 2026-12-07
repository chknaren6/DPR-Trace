"""Configured validation orchestration for evidence-backed cross-document checks."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4
from typing import Any

import fitz

from dpr_trace.configuration import validate_boq_rule
from dpr_trace.adapters.pdf_tables import StructureRow, TableExtraction, extract_configured_table
from dpr_trace.adapters.excel_boq import BoqRow, extract_boq_rows
from dpr_trace.citations import validate_evidence_reference
from dpr_trace.matching import pair_rows
from dpr_trace.models import (
    CheckOutcome,
    CheckRun,
    CheckRunResult,
    Evidence,
    Finding,
    MatchStatus,
    ReviewStatus,
    SourceFile,
)
from dpr_trace.provenance import sha256_bytes
from dpr_trace.rules.coverage import assess_table_coverage
from dpr_trace.rules.declared_counts import assess_declared_count_group
from dpr_trace.rules.boq_integrity import assess_boq_integrity
from dpr_trace.rules.spec_compliance import assess_spec_check
from dpr_trace.rules.structure import compare_span
from dpr_trace.rules.severity_policy import (
    SEVERITY_POLICY_VERSION,
    boq_arithmetic_severity,
    chainage_conflict_severity,
    span_conflict_severity,
    unmatched_structure_severity,
)


APP_VERSION = "0.2.0"


@dataclass(frozen=True)
class ValidationBundle:
    run: CheckRun
    source_files: tuple[SourceFile, ...]
    results: tuple[CheckRunResult, ...]
    findings: tuple[Finding, ...]
    evidence: tuple[Evidence, ...]
    coverage: dict[str, int]


def run_configured_validation(
    source_inputs: dict[str, tuple[SourceFile, bytes]],
    source_manifest: dict[str, Any],
    scope_manifest: dict[str, Any],
    rule_config: dict[str, Any],
    project_reference: str | None = None,
    boq_input: tuple[SourceFile, bytes] | None = None,
    boq_rule_config: dict[str, Any] | None = None,
    boq_integrity_rule_config: dict[str, Any] | None = None,
    span_rule_config: dict[str, Any] | None = None,
    coverage_rule_config: dict[str, Any] | None = None,
    presence_rule_config: dict[str, Any] | None = None,
    count_rule_config: dict[str, Any] | None = None,
    spec_rule_config: dict[str, Any] | None = None,
) -> ValidationBundle:
    """Run the configured comparisons after source role/hash/page verification."""
    sources_by_id = {
        item["source_id"]: item for item in source_manifest.get("sources", [])
    }
    source_roles = scope_manifest["source_ids_by_role"]
    source_files: list[SourceFile] = []
    source_content_by_id: dict[str, bytes] = {}
    source_by_role: dict[str, SourceFile] = {}

    for role, source_id in source_roles.items():
        expected = sources_by_id[source_id]
        if role not in source_inputs:
            raise ValueError(f"Required source role is missing: {role}")
        source_file, content = source_inputs[role]
        if source_file.file_hash != expected["sha256"]:
            raise ValueError(
                f"SOURCE_HASH_MISMATCH for role {role!r}: uploaded file does not match "
                "the configured source version. Update the manifest for a new version."
            )
        if source_file.page_count != int(expected["page_count"]):
            raise ValueError(
                f"PAGE_COUNT_MISMATCH for role {role!r}: expected "
                f"{expected['page_count']}, received {source_file.page_count}."
            )
        source_files.append(source_file)
        source_by_role[role] = source_file
        source_content_by_id[source_file.source_file_id] = content

    boq_scope = scope_manifest.get("boq_check")
    boq_source: SourceFile | None = None
    if boq_input is not None:
        if not boq_scope:
            raise ValueError("BOQ workbook supplied but no BOQ check is configured in scope.")
        if boq_rule_config is None:
            raise ValueError("BOQ workbook supplied but the R-BOQ-01 rule pack is unavailable.")
        validate_boq_rule(boq_rule_config, scope_manifest)
        inventory_by_id = {
            item["source_id"]: item for item in source_manifest.get("inventory", [])
        }
        inventory_item = inventory_by_id.get(boq_scope.get("source_inventory_id"))
        if inventory_item is None:
            raise ValueError("Configured BOQ workbook is missing from the source inventory.")
        boq_source, boq_content = boq_input
        if boq_source.file_hash != inventory_item["sha256"]:
            raise ValueError(
                "SOURCE_HASH_MISMATCH for BOQ workbook: uploaded file does not match the "
                "inventoried source version. Update the manifest for a new source version."
            )
        if boq_source.file_name != inventory_item["file_name"]:
            raise ValueError("BOQ_FILENAME_MISMATCH for the inventoried workbook.")
        if boq_source.file_type.casefold() != "xlsx" or boq_source.page_count != 0:
            raise ValueError("BOQ source metadata must describe an XLSX workbook with page_count=0.")
        if boq_source.source_file_id != f"sf_{boq_source.file_hash}":
            raise ValueError("SOURCE_FILE_ID_MISMATCH for the BOQ workbook.")
        if boq_source.file_hash != sha256_bytes(boq_content):
            raise ValueError("SOURCE_VERSION_HASH_MISMATCH for the BOQ workbook.")
        source_files.append(boq_source)
        source_content_by_id[boq_source.source_file_id] = boq_content

    run = create_check_run(
        tuple(source_files),
        project_reference or scope_manifest.get("project_reference"),
        str(scope_manifest.get("rule_pack_version", "prototype-pack-v1.0")),
        str(rule_config.get("severity_policy_version", SEVERITY_POLICY_VERSION)),
    )

    import time as _time
    _t_start = _time.monotonic()

    extracted: dict[str, TableExtraction] = {}
    for table_spec in scope_manifest.get("tables", []):
        source = source_by_role[table_spec["role"]]
        content = source_content_by_id[source.source_file_id]
        extracted[table_spec["table_id"]] = extract_configured_table(
            source, content, table_spec
        )

    evidence_by_id = {
        row.evidence.evidence_id: row.evidence
        for table in extracted.values()
        for row in table.rows
    }
    citation_issues: dict[str, tuple[str, ...]] = {}
    for table in extracted.values():
        if not table.rows:
            continue
        source = source_by_role[table.role]
        content = source_content_by_id[source.source_file_id]
        citation_issues.update(_table_citation_issues(table.rows, source, content))

    _t_extracted = _time.monotonic()

    results: list[CheckRunResult] = []
    findings: list[Finding] = []
    comparisons = {
        item["group_id"]: item for item in scope_manifest.get("comparisons", [])
    }
    for comparison in comparisons.values():
        left_table = extracted[comparison["left_table_id"]]
        right_table = extracted[comparison["right_table_id"]]
        if left_table.warnings or right_table.warnings:
            issues = [
                f"{left_table.table_id}:{issue}" for issue in left_table.warnings
            ] + [f"{right_table.table_id}:{issue}" for issue in right_table.warnings]
            results.append(_not_assessed_result(
                run=run,
                rule_config=rule_config,
                reason="SCOPE_ANCHOR_OR_EXTRACTION_WARNING",
                summary="Configured table scope could not be fully verified.",
                evidence_ids=tuple(
                    row.evidence.evidence_id
                    for row in left_table.rows + right_table.rows
                ),
                details={"scope_issues": issues},
            ))
            continue
        presence_mode = comparison.get("check_type") == "presence"
        if presence_mode:
            if presence_rule_config is None or comparison.get("rule_id") != str(
                presence_rule_config.get("rule_id")
            ):
                results.append(_not_assessed_result(
                    run=run,
                    rule_config=rule_config,
                    reason="PRESENCE_RULE_PACK_NOT_LOADED",
                    summary="Presence-parity rule pack is not loaded for this comparison.",
                    evidence_ids=(),
                    details={"comparison": comparison.get("group_id")},
                ))
                continue
            active_rule = presence_rule_config
        else:
            active_rule = rule_config

        if not left_table.rows or not right_table.rows:
            if not (presence_mode and (left_table.rows or right_table.rows)):
                results.append(_not_assessed_result(
                    run=run,
                    rule_config=active_rule,
                    reason="SOURCE_TABLE_EMPTY",
                    summary="One or both configured tables yielded no chainage rows.",
                    evidence_ids=tuple(
                        row.evidence.evidence_id
                        for row in left_table.rows + right_table.rows
                    ),
                    details={
                        "left_row_count": len(left_table.rows),
                        "right_row_count": len(right_table.rows),
                    },
                ))
                continue

        pairing = pair_rows(left_table.rows, right_table.rows, active_rule)
        for pair in pairing.pairs:
            if presence_mode:
                result = _presence_result(
                    run=run,
                    pair=pair,
                    rule_config=active_rule,
                    citation_issues=citation_issues,
                )
            else:
                result = _compare_pair(
                    run=run,
                    pair=pair,
                    rule_config=active_rule,
                    citation_issues=citation_issues,
                )
            results.append(result)
            if result.outcome == CheckOutcome.FINDING and not presence_mode:
                findings.append(Finding(
                    finding_id=f"finding_{uuid4().hex}",
                    result_id=result.result_id,
                    impact_type="Record-Consistency",
                    severity=chainage_conflict_severity(),
                    suggested_action=(
                        "Confirm the structure identity and reconcile the chainage against "
                        "the project’s governing source."
                    ),
                    review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
                    match_basis={**pair.basis, "match_status": pair.status.value},
                ))

        for row, side, counterpart in (
            [(row, left_table, right_table) for row in pairing.unmatched_left]
            + [(row, right_table, left_table) for row in pairing.unmatched_right]
        ):
            result = CheckRunResult(
                result_id=f"cr_{uuid4().hex}",
                run_id=run.run_id,
                check_id=str(active_rule["rule_id"]),
                rule_id=str(active_rule["rule_id"]),
                rule_version=str(active_rule["version"]),
                outcome=CheckOutcome.FINDING,
                evidence_ids=(row.evidence.evidence_id,),
                summary=(
                    f"{side.display_name} row {row.evidence.row_id} "
                    f"({row.evidence.raw_value}) has no counterpart in "
                    f"{counterpart.display_name}."
                ),
                details={
                    "unmatched_row": {
                        "table_id": row.table_id,
                        "row_id": row.evidence.row_id,
                        "raw_value": row.evidence.raw_value,
                        "page": row.evidence.page,
                    },
                    "counterpart_table_id": counterpart.table_id,
                    "identity_fields_used": list(pairing.identity_fields_used),
                    "identity_fields_dropped": pairing.identity_fields_dropped,
                    "candidate_policy": active_rule.get("sequence_pairing"),
                },
                match_status=MatchStatus.UNMATCHED,
            )
            results.append(result)
            findings.append(Finding(
                finding_id=f"finding_{uuid4().hex}",
                result_id=result.result_id,
                impact_type="Record-Completeness",
                severity=unmatched_structure_severity(),
                suggested_action=(
                    "Confirm whether the structure is genuinely absent from "
                    f"{counterpart.display_name} or recorded under a different "
                    "designation or section; reconcile the two documents."
                ),
                review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
                match_basis={
                    "match_status": "UNMATCHED",
                    "basis": "Row present in one configured source with no pairable counterpart.",
                    "identity_fields_used": list(pairing.identity_fields_used),
                    "officer_confirmation_required": True,
                },
            ))

        if comparison.get("span_check") and span_rule_config is not None:
            span_pairing = pair_rows(left_table.rows, right_table.rows, span_rule_config)
            for pair in span_pairing.pairs:
                span_result = compare_span(run, pair, span_rule_config, citation_issues)
                results.append(span_result)
                if span_result.outcome == CheckOutcome.FINDING:
                    findings.append(Finding(
                        finding_id=f"finding_{uuid4().hex}",
                        result_id=span_result.result_id,
                        impact_type="Record-Consistency",
                        severity=span_conflict_severity(),
                        suggested_action=(
                            "Confirm the governing span arrangement with the design "
                            "team and reconcile the two documents and the GAD."
                        ),
                        review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
                        match_basis={**pair.basis, "match_status": pair.status.value},
                    ))

    _t_compared = _time.monotonic()

    coverage_scope = scope_manifest.get("coverage_check") or {}
    if coverage_scope and coverage_rule_config is not None:
        configured_tables = coverage_scope.get("tables", "all")
        for table in extracted.values():
            if configured_tables != "all" and table.table_id not in configured_tables:
                continue
            coverage_outcome = assess_table_coverage(
                run, table, coverage_rule_config, citation_issues
            )
            results.extend(coverage_outcome.results)
            findings.extend(coverage_outcome.findings)

    for group in scope_manifest.get("declared_count_checks", []):
        count_outcome = assess_declared_count_group(
            run,
            group,
            extracted,
            source_by_role,
            source_content_by_id,
            count_rule_config or {},
        )
        evidence_by_id.update({item.evidence_id: item for item in count_outcome.evidence})
        results.extend(count_outcome.results)
        findings.extend(count_outcome.findings)

    _t_coverage = _time.monotonic()

    if boq_source is not None and boq_rule_config is not None and boq_scope is not None:
        boq_extraction = extract_boq_rows(
            boq_source,
            source_content_by_id[boq_source.source_file_id],
            boq_rule_config,
        )
        for row in boq_extraction.rows:
            evidence_by_id.update({item.evidence_id: item for item in row.evidence})
            result = _check_boq_row(run, row, boq_rule_config, boq_source)
            results.append(result)
            if result.outcome == CheckOutcome.FINDING:
                findings.append(Finding(
                    finding_id=f"finding_{uuid4().hex}",
                    result_id=result.result_id,
                    impact_type="Quantity-Cost",
                    severity=boq_arithmetic_severity(),
                    suggested_action=(
                        "Review the cited quantity, rate and amount cells and confirm the "
                        "source calculation and displayed precision."
                    ),
                    review_status=ReviewStatus.OPEN,
                    match_basis={
                        "match_status": "NOT_APPLICABLE",
                        "basis": "Single-row arithmetic check; no cross-document identity match.",
                    },
                ))
        if not boq_extraction.rows:
            results.append(_not_assessed_result(
                run=run,
                rule_config=boq_rule_config,
                reason=(boq_extraction.warnings[0] if boq_extraction.warnings else "NO_ITEM_ROWS_FOUND"),
                summary=(
                    f"BOQ arithmetic not assessed for worksheet {boq_extraction.sheet_name}: "
                    "no usable item rows were extracted."
                ),
                evidence_ids=(),
                details={
                    "worksheet": boq_extraction.sheet_name,
                    "header_row": boq_extraction.header_row,
                    "warnings": list(boq_extraction.warnings),
                },
            ))
        if boq_integrity_rule_config is not None:
            integrity = assess_boq_integrity(
                run,
                boq_extraction,
                boq_source,
                source_content_by_id[boq_source.source_file_id],
                boq_integrity_rule_config,
            )
            evidence_by_id.update({item.evidence_id: item for item in integrity.evidence})
            results.extend(integrity.results)
            findings.extend(integrity.findings)

    readability_roles = scope_manifest.get("readability_checks")
    if readability_roles:
        wanted = set(source_roles) if readability_roles == "all" else set(
            readability_roles
        )
        for role in sorted(wanted & set(source_roles)):
            source = source_by_role.get(role)
            if source is None:
                continue
            results.append(_readability_result(
                run, source, source_content_by_id[source.source_file_id]
            ))

    for spec_check in scope_manifest.get("spec_checks", []):
        spec_source = source_by_role.get(str(spec_check.get("role") or ""))
        if spec_source is None:
            results.append(_not_assessed_result(
                run=run,
                rule_config=spec_rule_config or {"rule_id": "R-CODE-01", "version": "1.0.0"},
                reason="SPEC_ROLE_UNCONFIGURED",
                summary=(
                    f"{spec_check.get('label', spec_check.get('check_id', 'Spec check'))}: "
                    f"NOT_ASSESSED — role {spec_check.get('role')!r} is not in this run."
                ),
                evidence_ids=(),
                details={"spec_check": True, "spec": spec_check},
            ))
            continue
        spec_outcome = assess_spec_check(
            run,
            spec_check,
            spec_source,
            source_content_by_id[spec_source.source_file_id],
            spec_rule_config or {},
        )
        evidence_by_id.update({item.evidence_id: item for item in spec_outcome.evidence})
        results.extend(spec_outcome.results)
        findings.extend(spec_outcome.findings)

    configured_spec_ids = {
        str(spec.get("check_id") or spec.get("rule_id") or "R-CODE-01")
        for spec in scope_manifest.get("spec_checks", [])
    }
    for coverage_spec in scope_manifest.get("coverage_only_checks", []):
        if boq_source is not None and coverage_spec.get("check_id") == "R-BOQ-01":
            continue
        if coverage_spec.get("check_id") in configured_spec_ids:
            continue
        results.append(_coverage_result(run, coverage_spec))

    coverage = {outcome.value: 0 for outcome in CheckOutcome}
    for result in results:
        coverage[result.outcome.value] += 1
    _t_done = _time.monotonic()
    run = replace(
        run,
        profile={
            "extraction_seconds": round(_t_extracted - _t_start, 3),
            "matching_seconds": round(_t_compared - _t_extracted, 3),
            "coverage_seconds": round(_t_coverage - _t_compared, 3),
            "boq_seconds": round(_t_done - _t_coverage, 3),
            "total_seconds": round(_t_done - _t_start, 3),
            "tables_extracted": len(extracted),
            "rows_extracted": sum(len(table.rows) for table in extracted.values()),
            "results_count": len(results),
            "source_pages": sum(source.page_count for source in source_files),
        },
    )
    return ValidationBundle(
        run=run,
        source_files=tuple(source_files),
        results=tuple(results),
        findings=tuple(findings),
        evidence=tuple(evidence_by_id.values()),
        coverage=coverage,
    )


def _check_boq_row(
    run: CheckRun,
    row: BoqRow,
    rule_config: dict[str, Any],
    source: SourceFile,
) -> CheckRunResult:
    evidence_ids = tuple(item.evidence_id for item in row.evidence)
    required_count = int(rule_config.get("required_evidence_count", 3))
    details: dict[str, Any] = {
        "worksheet": row.evidence[0].worksheet_name if row.evidence else rule_config["sheet_name"],
        "row_number": row.row_number,
        "item_identifier": row.item_identifier,
        "description": row.description,
        "formula": "quantity × rate",
        "normalization_rule": "EXCEL_NUMBER_FORMAT_PRECISION_V1",
        "rounding_places": row.rounding_places,
        "rounding_basis": "Displayed precision from the source amount-cell number format.",
        "extraction_issues": list(row.extraction_issues),
        "source_hash": source.file_hash,
    }
    citation_issues = _boq_citation_issues(row, source)
    if len(evidence_ids) != required_count:
        return _not_assessed_result(
            run, rule_config, "EVIDENCE_CARDINALITY",
            f"R-BOQ-01 needs {required_count} cited cells (quantity, rate and amount); "
            f"this row produced {len(evidence_ids)}.", evidence_ids, details,
        )
    if citation_issues:
        details["citation_issues"] = citation_issues
        return _not_assessed_result(
            run, rule_config, "CITATION_INVALID",
            "Workbook cell citation validation failed; arithmetic was not assessed.",
            evidence_ids, details,
        )
    if row.extraction_issues:
        return _not_assessed_result(
            run, rule_config, row.extraction_issues[0],
            "A required BOQ value or source precision could not be verified.",
            evidence_ids, details,
        )

    from decimal import Decimal, ROUND_HALF_UP

    from dpr_trace.money import (  # noqa: PLC0415
        format_inr,
        multiply_to_paise,
        to_paise,
    )

    quantum = Decimal(1).scaleb(-int(row.rounding_places or 0))
    calculated = (row.quantity * row.rate).quantize(quantum, rounding=ROUND_HALF_UP)
    displayed_amount = row.amount.quantize(quantum, rounding=ROUND_HALF_UP)
    calculated_paise = multiply_to_paise(row.quantity, row.rate)
    stated_paise = to_paise(row.amount)
    delta_paise = abs(calculated_paise - stated_paise)
    details.update({
        "quantity": str(row.quantity),
        "rate": str(row.rate),
        "calculated_amount": str(calculated),
        "source_amount": str(displayed_amount),
        "amount_delta": str(abs(calculated - displayed_amount)),
        "calculated_paise": calculated_paise,
        "stated_paise": stated_paise,
        "delta_paise": delta_paise,
        "calculated_inr": format_inr(calculated_paise),
        "stated_inr": format_inr(stated_paise),
        "delta_inr": format_inr(delta_paise),
    })
    outcome = CheckOutcome.PASS if calculated == displayed_amount else CheckOutcome.FINDING
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=str(rule_config["rule_id"]),
        rule_id=str(rule_config["rule_id"]),
        rule_version=str(rule_config["version"]),
        outcome=outcome,
        evidence_ids=evidence_ids,
        summary=(
            f"BOQ row {row.row_number}: {row.quantity} × {row.rate} = {calculated}; "
            f"source amount {displayed_amount} (precision {row.rounding_places} dp)."
        ),
        details=details,
    )


def _boq_citation_issues(row: BoqRow, source: SourceFile) -> list[str]:
    issues: list[str] = []
    for evidence in row.evidence:
        expected = sha256("|".join((
            source.file_hash,
            evidence.worksheet_name or "",
            evidence.cell_ref or "",
            evidence.locator.rsplit("(", maxsplit=1)[-1].rstrip(")"),
            evidence.raw_value,
            evidence.formula_text or "",
        )).encode("utf-8")).hexdigest()
        if source.file_hash != evidence.source_file_id.removeprefix("sf_"):
            issues.append(f"SOURCE_FILE_HASH_MISMATCH:{evidence.evidence_id}")
        if evidence.evidence_hash != expected or evidence.evidence_id != f"ev_{expected}":
            issues.append(f"EVIDENCE_HASH_MISMATCH:{evidence.evidence_id}")
        if evidence.page != 0 or not evidence.worksheet_name or not evidence.cell_ref:
            issues.append(f"WORKBOOK_LOCATOR_INVALID:{evidence.evidence_id}")
    return issues


def create_check_run(
    source_files: tuple[SourceFile, ...],
    project_reference: str | None = None,
    rule_pack_version: str = "prototype-pack-v1.0",
    severity_policy_version: str = SEVERITY_POLICY_VERSION,
) -> CheckRun:
    return CheckRun(
        run_id=f"run_{uuid4().hex}",
        timestamp=datetime.now(timezone.utc).isoformat(),
        app_version=APP_VERSION,
        rule_pack_version=rule_pack_version,
        project_reference=project_reference,
        source_file_ids=tuple(source.source_file_id for source in source_files),
        severity_policy_version=severity_policy_version,
    )


def _compare_pair(
    run: CheckRun,
    pair: Any,
    rule_config: dict[str, Any],
    citation_issues: dict[str, tuple[str, ...]],
) -> CheckRunResult:
    left, right = pair.left.evidence, pair.right.evidence
    evidence_ids = (left.evidence_id, right.evidence_id)
    details: dict[str, Any] = {
        "match_basis": pair.basis,
        "left_table_id": pair.left.table_id,
        "right_table_id": pair.right.table_id,
    }
    issues = citation_issues.get(left.evidence_id, ()) + citation_issues.get(right.evidence_id, ())
    if len(evidence_ids) != int(rule_config.get("required_evidence_per_side", 1)) * 2:
        return _not_assessed_result(
            run, rule_config, "EVIDENCE_CARDINALITY",
            "R-CH-01 requires evidence from both compared sources.", evidence_ids, details,
        )
    if issues:
        details["citation_issues"] = list(issues)
        return _not_assessed_result(
            run, rule_config, "CITATION_INVALID",
            "Citation validation failed; the comparison is not assessed.", evidence_ids, details,
        )
    if left.extraction_quality == "LOW" or right.extraction_quality == "LOW":
        return _not_assessed_result(
            run, rule_config, "LOW_EXTRACTION_QUALITY",
            "One or both source values have low extraction quality.", evidence_ids, details,
        )
    try:
        left_metres = int(left.normalized_value)
        right_metres = int(right.normalized_value)
    except (TypeError, ValueError):
        return _not_assessed_result(
            run, rule_config, "CHAINAGE_NORMALIZATION_FAILED",
            "One or both chainage values could not be normalized.", evidence_ids, details,
        )

    delta = abs(left_metres - right_metres)
    details.update({
        "left_metres": left_metres,
        "right_metres": right_metres,
        "delta_metres": delta,
        "normalization_rule": "CHAINAGE_KM_PLUS_M_V1",
    })
    outcome = CheckOutcome.PASS if delta == 0 else CheckOutcome.FINDING
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=str(rule_config["rule_id"]),
        rule_id=str(rule_config["rule_id"]),
        rule_version=str(rule_config["version"]),
        outcome=outcome,
        evidence_ids=evidence_ids,
        summary=f"Chainage delta: {delta} m.",
        details=details,
        match_status=pair.status,
    )


def _presence_result(
    run: CheckRun,
    pair: Any,
    rule_config: dict[str, Any],
    citation_issues: dict[str, tuple[str, ...]],
) -> CheckRunResult:
    left, right = pair.left.evidence, pair.right.evidence
    evidence_ids = (left.evidence_id, right.evidence_id)
    details: dict[str, Any] = {
        "presence_check": True,
        "match_basis": pair.basis,
        "left_table_id": pair.left.table_id,
        "right_table_id": pair.right.table_id,
        "identity_chainage_m": pair.left.attributes.get("chainage_m"),
        "note": (
            "Chainage is the record identifier for this comparison; a PASS "
            "states the location is recorded in both documents, not an "
            "independently verified chainage."
        ),
    }
    issues = citation_issues.get(left.evidence_id, ()) + citation_issues.get(right.evidence_id, ())
    if issues:
        details["citation_issues"] = list(issues)
        return _not_assessed_result(
            run, rule_config, "CITATION_INVALID",
            "Citation validation failed; the presence comparison is not assessed.",
            evidence_ids, details,
        )
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=str(rule_config["rule_id"]),
        rule_id=str(rule_config["rule_id"]),
        rule_version=str(rule_config["version"]),
        outcome=CheckOutcome.PASS,
        evidence_ids=evidence_ids,
        summary=f"Recorded in both documents at {left.raw_value}.",
        details=details,
        match_status=pair.status,
    )


def _not_assessed_result(
    run: CheckRun,
    rule_config: dict[str, Any],
    reason: str,
    summary: str,
    evidence_ids: tuple[str, ...],
    details: dict[str, Any],
) -> CheckRunResult:
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=str(rule_config["rule_id"]),
        rule_id=str(rule_config["rule_id"]),
        rule_version=str(rule_config["version"]),
        outcome=CheckOutcome.NOT_ASSESSED,
        evidence_ids=evidence_ids,
        summary=summary,
        details=details,
        not_assessed_reason=reason,
    )


def _readability_result(run: CheckRun, source: SourceFile, content: bytes) -> CheckRunResult:
    """R-TXT-01: every configured source page must carry a usable text layer."""
    from dpr_trace.extractors.pdf import scan_text_layer  # noqa: PLC0415

    scan = scan_text_layer(content)
    unreadable = scan["unreadable_pages"]
    details = {
        "readability_check": True,
        "source": source.file_name,
        "page_count": scan["page_count"],
        "unreadable_pages": unreadable,
        "per_page": scan["pages"],
    }
    if unreadable:
        return CheckRunResult(
            result_id=f"cr_{uuid4().hex}",
            run_id=run.run_id,
            check_id="R-TXT-01",
            rule_id="R-TXT-01",
            rule_version="1.0.0",
            outcome=CheckOutcome.FINDING,
            evidence_ids=(),
            summary=(
                f"{source.file_name}: {len(unreadable)} of {scan['page_count']} pages "
                f"have no machine-readable text layer (pages {unreadable[:5]}); "
                "checks citing those pages cannot run until OCR or a text-layer "
                "source is supplied."
            ),
            details=details,
        )
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id="R-TXT-01",
        rule_id="R-TXT-01",
        rule_version="1.0.0",
        outcome=CheckOutcome.PASS,
        evidence_ids=(),
        summary=(
            f"{source.file_name}: all {scan['page_count']} pages carry a usable "
            "text layer."
        ),
        details=details,
    )


def _coverage_result(run: CheckRun, coverage_spec: dict[str, Any]) -> CheckRunResult:
    check_id = str(coverage_spec["check_id"])
    verdict = coverage_spec.get("verdict_status")
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=check_id,
        rule_id=check_id,
        rule_version=str(coverage_spec["rule_version"]),
        outcome=CheckOutcome.NOT_ASSESSED,
        evidence_ids=(),
        summary=f"{coverage_spec['label']}: NOT_ASSESSED — {coverage_spec['summary']}",
        details={"coverage_only": True},
        not_assessed_reason=str(coverage_spec["reason"]),
        verdict_status=str(verdict) if verdict else None,
        verdict_abstention_reason=str(coverage_spec["summary"]) if verdict else None,
    )


def _table_citation_issues(
    rows: tuple[StructureRow, ...], source: SourceFile, content: bytes
) -> dict[str, tuple[str, ...]]:
    if source.file_hash != sha256_bytes(content):
        return {row.evidence.evidence_id: ("SOURCE_VERSION_HASH_MISMATCH",) for row in rows}
    if f"sf_{source.file_hash}" != source.source_file_id:
        return {row.evidence.evidence_id: ("SOURCE_FILE_ID_MISMATCH",) for row in rows}
    issues_by_id = {}
    with fitz.open(stream=content, filetype="pdf") as document:
        for row in rows:
            evidence = row.evidence
            evidence_identity = (
                f"{source.source_file_id}:{evidence.page}:{evidence.table_id}:"
                f"{evidence.row_id}:{evidence.raw_value}"
            )
            expected_hash = sha256(evidence_identity.encode("utf-8")).hexdigest()
            if evidence.evidence_hash != expected_hash or evidence.evidence_id != f"ev_{expected_hash}":
                issues_by_id[evidence.evidence_id] = ("EVIDENCE_HASH_MISMATCH",)
                continue
            if not evidence.crop_reference or source.file_hash not in evidence.crop_reference:
                issues_by_id[evidence.evidence_id] = ("CROP_REFERENCE_HASH_MISMATCH",)
                continue
            if not 1 <= evidence.page <= document.page_count:
                issues_by_id[evidence.evidence_id] = ("PAGE_OUT_OF_RANGE",)
                continue
            page = document[evidence.page - 1]
            issues_by_id[evidence.evidence_id] = validate_evidence_reference(
                evidence=evidence,
                source_file=source,
                page_width=float(page.rect.width),
                page_height=float(page.rect.height),
                page_text=page.get_text("text"),
            )
    return issues_by_id
