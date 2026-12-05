"""Orchestration for the first evidence-backed cross-document validation slice."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

import fitz

from dpr_trace.adapters.nh753b import (
    StructureRow,
    extract_nh753b_table,
)
from dpr_trace.citations import validate_evidence_reference
from dpr_trace.matching import MatchProfile, find_candidates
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
from dpr_trace.rules.chainage import RULE_ID, RULE_VERSION, compare_chainage
from dpr_trace.rules.severity_policy import (
    SEVERITY_POLICY_VERSION,
    chainage_conflict_severity,
)


APP_VERSION = "0.1.0"
RULE_PACK_VERSION = "prototype-pack-v1.0"


@dataclass(frozen=True)
class ValidationBundle:
    run: CheckRun
    source_files: tuple[SourceFile, ...]
    results: tuple[CheckRunResult, ...]
    findings: tuple[Finding, ...]
    evidence: tuple[Evidence, ...]
    coverage: dict[str, int]


def run_nh753b_sample_validation(
    report_source: SourceFile,
    report_content: bytes,
    schedule_source: SourceFile,
    schedule_content: bytes,
    project_reference: str | None = None,
) -> ValidationBundle:
    """Run the supported NH-753B flyover and LVUP comparisons end to end."""
    sources = (report_source, schedule_source)
    run = create_check_run(sources, project_reference)
    extracted = {
        ("main_report", "flyover"): extract_nh753b_table(
            report_source, report_content, "main_report", "flyover"
        ),
        ("schedule_b", "flyover"): extract_nh753b_table(
            schedule_source, schedule_content, "schedule_b", "flyover"
        ),
        ("main_report", "lvup"): extract_nh753b_table(
            report_source, report_content, "main_report", "lvup"
        ),
        ("schedule_b", "lvup"): extract_nh753b_table(
            schedule_source, schedule_content, "schedule_b", "lvup"
        ),
    }
    source_and_bytes = {
        report_source.source_file_id: (report_source, report_content),
        schedule_source.source_file_id: (schedule_source, schedule_content),
    }
    citation_issues = {}
    for table in extracted.values():
        if not table.rows:
            continue
        source, content = source_and_bytes[table.rows[0].evidence.source_file_id]
        citation_issues.update(_table_citation_issues(table.rows, source, content))

    results: list[CheckRunResult] = []
    findings: list[Finding] = []
    for kind in ("flyover", "lvup"):
        group_results, group_findings = validate_chainage_tables(
            extracted[("main_report", kind)].rows,
            extracted[("schedule_b", kind)].rows,
            run,
            kind,
            citation_issues,
        )
        results.extend(group_results)
        findings.extend(group_findings)

    results.extend(_scope_not_assessed_results(run))

    evidence_by_id = {
        row.evidence.evidence_id: row.evidence
        for table in extracted.values()
        for row in table.rows
    }
    coverage = {outcome.value: 0 for outcome in CheckOutcome}
    for result in results:
        coverage[result.outcome.value] += 1

    return ValidationBundle(
        run=run,
        source_files=sources,
        results=tuple(results),
        findings=tuple(findings),
        evidence=tuple(evidence_by_id.values()),
        coverage=coverage,
    )


def _scope_not_assessed_results(run: CheckRun) -> tuple[CheckRunResult, ...]:
    """Record prototype coverage boundaries instead of implying those checks ran."""
    scopes = (
        (
            "R-BOQ-01",
            "BOQ arithmetic",
            "NO_BOQ_WORKBOOK_IN_RUN",
            "No BOQ workbook was selected for this validation run.",
            None,
        ),
        (
            "R-COMP-01",
            "Completeness",
            "NO_COMPLETENESS_CHECKLIST_SUPPLIED",
            "No source-defined completeness checklist was loaded for this run.",
            None,
        ),
        (
            "R-CODE-01",
            "Code compliance",
            "NO_CITED_CLAUSE_TEXT_AND_VERSION_LOADED",
            "No exact governing clause text and version were loaded for validation.",
            "ABSTAINED",
        ),
    )
    return tuple(
        CheckRunResult(
            result_id=f"cr_{uuid4().hex}",
            run_id=run.run_id,
            check_id=rule_id,
            rule_id=rule_id,
            rule_version="1.0.0",
            outcome=CheckOutcome.NOT_ASSESSED,
            evidence_ids=(),
            summary=f"{label}: NOT_ASSESSED — {message}",
            details={"coverage_only": True},
            not_assessed_reason=reason,
            verdict_status=verdict_status,
            verdict_abstention_reason=(
                message if verdict_status == "ABSTAINED" else None
            ),
        )
        for rule_id, label, reason, message, verdict_status in scopes
    )


def create_check_run(
    source_files: tuple[SourceFile, ...],
    project_reference: str | None = None,
) -> CheckRun:
    return CheckRun(
        run_id=f"run_{uuid4().hex}",
        timestamp=datetime.now(timezone.utc).isoformat(),
        app_version=APP_VERSION,
        rule_pack_version=RULE_PACK_VERSION,
        project_reference=project_reference,
        source_file_ids=tuple(source.source_file_id for source in source_files),
        severity_policy_version=SEVERITY_POLICY_VERSION,
    )


def validate_chainage_tables(
    report_rows: tuple[StructureRow, ...],
    schedule_rows: tuple[StructureRow, ...],
    run: CheckRun,
    structure_kind: str,
    citation_issues: dict[str, tuple[str, ...]] | None = None,
) -> tuple[tuple[CheckRunResult, ...], tuple[Finding, ...]]:
    """Compare matched rows; LVUP sequence is only a candidate association clue."""
    results: list[CheckRunResult] = []
    findings: list[Finding] = []
    left = tuple(sorted(report_rows, key=lambda row: row.sequence_number))
    right = tuple(sorted(schedule_rows, key=lambda row: row.sequence_number))

    if structure_kind == "lvup":
        pairings = _sequence_candidate_pairs(left, right)
    else:
        profile = MatchProfile(
            rule_id=RULE_ID,
            identity_fields=("structure_type", "span_arrangement"),
            tested_field="chainage",
            confirm_unique_attribute_match=True,
        )
        pairings = _unique_attribute_pairs(left, right, profile)

    for report_row, schedule_row, match_status, basis in pairings:
        result = compare_chainage(
            run_id=run.run_id,
            left=report_row.evidence,
            right=schedule_row.evidence,
            match_status=match_status,
            match_basis=basis,
            citation_issues=(
                (citation_issues or {}).get(report_row.evidence.evidence_id, ())
                + (citation_issues or {}).get(schedule_row.evidence.evidence_id, ())
            ),
        )
        results.append(result)
        if result.outcome == CheckOutcome.FINDING:
            findings.append(
                Finding(
                    finding_id=f"finding_{uuid4().hex}",
                    result_id=result.result_id,
                    impact_type="Record-Consistency",
                    severity=chainage_conflict_severity(),
                    suggested_action=(
                        "Confirm the structure identity and reconcile the chainage against "
                        "the project’s governing source."
                    ),
                    review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
                    match_basis={**basis, "match_status": match_status.value},
                )
            )

    evidence = [row.evidence for row in left + right]
    if not left or not right:
        reason = "NO_ROWS_EXTRACTED" if not left and not right else "SOURCE_TABLE_EMPTY"
        results.append(
            CheckRunResult(
                result_id=f"cr_{uuid4().hex}",
                run_id=run.run_id,
                check_id=RULE_ID,
                rule_id=RULE_ID,
                rule_version=RULE_VERSION,
                outcome=CheckOutcome.NOT_ASSESSED,
                evidence_ids=tuple(item.evidence_id for item in evidence),
                summary=f"R-CH-01 not assessed: {reason}.",
                details={"report_row_count": len(left), "schedule_row_count": len(right)},
                not_assessed_reason=reason,
            )
        )
        return tuple(results), tuple(findings)

    # If identity/row counts prevent comparison, show explicit coverage instead of silence.
    if len(results) < max(len(left), len(right)):
        reason = "UNMATCHED_OR_AMBIGUOUS_STRUCTURE_IDENTITY"
        results.append(
            CheckRunResult(
                result_id=f"cr_{uuid4().hex}",
                run_id=run.run_id,
                check_id=RULE_ID,
                rule_id=RULE_ID,
                rule_version=RULE_VERSION,
                outcome=CheckOutcome.NOT_ASSESSED,
                evidence_ids=tuple(item.evidence_id for item in evidence),
                summary=f"Some rows were not compared: {reason}.",
                details={
                    "left_row_count": len(left),
                    "right_row_count": len(right),
                    "paired_row_count": len(pairings),
                },
                not_assessed_reason=reason,
            )
        )
    return tuple(results), tuple(findings)


def _sequence_candidate_pairs(
    left: tuple[StructureRow, ...], right: tuple[StructureRow, ...]
) -> list[tuple[StructureRow, StructureRow, MatchStatus, dict[str, object]]]:
    """Pair same-sequence LVUP rows only when both table lists have equal structure."""
    if len(left) != len(right):
        return []
    pairings = []
    for left_row, right_row in zip(left, right, strict=True):
        if (
            left_row.structure_type != right_row.structure_type
            or left_row.span_arrangement != right_row.span_arrangement
            or left_row.sequence_number != right_row.sequence_number
        ):
            continue
        basis = {
            "match_basis": "CANDIDATE_MATCH",
            "identity_fields": ["structure_type", "span_arrangement"],
            "identity_values": {
                "structure_type": left_row.structure_type,
                "span_arrangement": left_row.span_arrangement,
            },
            "supporting_clues": {"sequence_number": left_row.sequence_number},
            "tested_field_excluded": "chainage",
            "identity_is_non_unique": True,
            "officer_confirmation_required": True,
            "left_identity_evidence_id": left_row.evidence.evidence_id,
            "right_identity_evidence_id": right_row.evidence.evidence_id,
        }
        pairings.append((left_row, right_row, MatchStatus.CANDIDATE_MATCH, basis))
    return pairings


def _unique_attribute_pairs(
    left: tuple[StructureRow, ...],
    right: tuple[StructureRow, ...],
    profile: MatchProfile,
) -> list[tuple[StructureRow, StructureRow, MatchStatus, dict[str, object]]]:
    profile.validate()
    pairings = []
    right_records = [
        {
            "record_id": row.record_id,
            "structure_type": row.structure_type,
            "span_arrangement": row.span_arrangement,
        }
        for row in right
    ]
    by_id = {row.record_id: row for row in right}
    left_signatures = [
        (row.structure_type, row.span_arrangement) for row in left
    ]
    for row in left:
        signature = (row.structure_type, row.span_arrangement)
        if left_signatures.count(signature) != 1:
            continue
        decision = find_candidates(
            {
                "record_id": row.record_id,
                "structure_type": row.structure_type,
                "span_arrangement": row.span_arrangement,
            },
            right_records,
            profile,
        )
        if len(decision.candidate_ids) != 1:
            continue
        partner = by_id[decision.candidate_ids[0]]
        basis = {
            "match_basis": "UNIQUE_ATTRIBUTE_MATCH",
            **decision.basis,
            "identity_values": {
                "structure_type": row.structure_type,
                "span_arrangement": row.span_arrangement,
            },
            "tested_field_excluded": "chainage",
            "uniqueness_checked_in_other_document": True,
            "left_identity_evidence_id": row.evidence.evidence_id,
            "right_identity_evidence_id": partner.evidence.evidence_id,
        }
        pairings.append((row, partner, decision.status, basis))
    return pairings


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
                f"{source.source_file_id}:{evidence.page}:"
                f"{evidence.locator}:{evidence.raw_value}"
            )
            expected_evidence_hash = sha256(evidence_identity.encode("utf-8")).hexdigest()
            if (
                evidence.evidence_hash != expected_evidence_hash
                or evidence.evidence_id != f"ev_{expected_evidence_hash}"
            ):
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
