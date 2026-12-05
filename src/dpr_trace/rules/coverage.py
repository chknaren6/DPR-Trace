"""R-COV-01: per-table chainage coverage scan.

Deterministic checks over one extracted table: duplicate chainages, ordering
anomalies and the largest spacing between consecutive chainages. It never
guesses which row is wrong; anomalies are raised for officer review with the
cited rows attached.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from dpr_trace.models import CheckOutcome, CheckRun, CheckRunResult, Finding, ReviewStatus


RULE_ID = "R-COV-01"
RULE_VERSION = "1.0.0"


@dataclass(frozen=True)
class CoverageOutcome:
    results: tuple[CheckRunResult, ...]
    findings: tuple[Finding, ...]


def assess_table_coverage(
    run: CheckRun,
    table: Any,
    rule_config: dict[str, Any],
    citation_issues: dict[str, tuple[str, ...]],
) -> CoverageOutcome:
    """Scan one extracted table for duplicate, out-of-order and gapped chainages."""
    rule_id = str(rule_config.get("rule_id", RULE_ID))
    rule_version = str(rule_config.get("version", RULE_VERSION))
    rows = [
        row for row in table.rows
        if row.evidence.normalized_value is not None
    ]
    if not rows:
        if getattr(table, "expect_declared_nil", False):
            return CoverageOutcome(
                results=(_coverage_result(
                    run, rule_id, rule_version, CheckOutcome.PASS,
                    (
                        f"{table.display_name}: section declares Nil and no "
                        "chainage rows were extracted — consistent."
                    ),
                    (), {
                        "table_id": table.table_id,
                        "declared_nil": True,
                        "row_count": 0,
                    },
                ),),
                findings=(),
            )
        return CoverageOutcome(
            results=(_coverage_result(
                run, rule_id, rule_version, CheckOutcome.NOT_ASSESSED,
                f"{table.display_name}: no normalized chainage rows to scan.",
                (), {"table_id": table.table_id},
                not_assessed_reason="NO_CHAINAGE_ROWS",
            ),),
            findings=(),
        )

    if getattr(table, "expect_declared_nil", False):
        result = _coverage_result(
            run, rule_id, rule_version, CheckOutcome.FINDING,
            (
                f"{table.display_name}: section declares Nil but "
                f"{len(rows)} chainage row(s) were extracted."
            ),
            tuple(row.evidence.evidence_id for row in rows),
            {
                "table_id": table.table_id,
                "declared_nil": True,
                "row_count": len(rows),
            },
        )
        return CoverageOutcome(
            results=(result,),
            findings=(Finding(
                finding_id=f"finding_{uuid4().hex}",
                result_id=result.result_id,
                impact_type="Record-Completeness",
                severity="Major",
                suggested_action=(
                    "Confirm whether the declared Nil section is wrong or the "
                    "extracted rows belong to another section; reconcile the schedule."
                ),
                review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
                match_basis={
                    "match_status": "NOT_APPLICABLE",
                    "basis": "Declared-nil expectation checked against extracted rows.",
                },
            ),),
        )

    by_metres: dict[int, list[Any]] = {}
    for row in rows:
        by_metres.setdefault(int(row.evidence.normalized_value), []).append(row)
    duplicate_groups = [
        sorted(group, key=lambda row: row.sequence_number or 0)
        for metres, group in sorted(by_metres.items())
        if len(group) > 1
    ]

    sequence_ordered = sorted(
        rows, key=lambda row: (row.sequence_number is None, row.sequence_number or 0)
    )
    ordering_issues: list[dict[str, Any]] = []
    peak = int(sequence_ordered[0].evidence.normalized_value)
    for row in sequence_ordered[1:]:
        metres = int(row.evidence.normalized_value)
        if metres < peak:
            ordering_issues.append({
                "row_id": row.evidence.row_id,
                "chainage_m": metres,
                "previous_chainage_m": peak,
            })
        else:
            peak = metres

    sorted_metres = sorted(by_metres)
    gaps = [
        {"from_m": low, "to_m": high, "gap_m": high - low}
        for low, high in zip(sorted_metres, sorted_metres[1:])
    ]
    gaps.sort(key=lambda item: item["gap_m"], reverse=True)

    cited_issue_count = sum(
        1 for row in rows if row.evidence.evidence_id in citation_issues
    )
    details: dict[str, Any] = {
        "table_id": table.table_id,
        "display_name": table.display_name,
        "role": table.role,
        "row_count": len(rows),
        "distinct_chainages": len(by_metres),
        "chainage_min_m": sorted_metres[0],
        "chainage_max_m": sorted_metres[-1],
        "duplicate_chainage_groups": [
            {
                "chainage_m": int(group[0].evidence.normalized_value),
                "row_ids": [row.evidence.row_id for row in group],
            }
            for group in duplicate_groups
        ],
        "ordering_issues": ordering_issues,
        "largest_gaps": gaps[:5],
        "cited_rows_with_citation_issues": cited_issue_count,
    }
    evidence_ids = tuple(
        row.evidence.evidence_id
        for group in duplicate_groups
        for row in group
    )

    findings: list[Finding] = []
    results: list[CheckRunResult] = []
    if duplicate_groups:
        result = _coverage_result(
            run, rule_id, rule_version, CheckOutcome.FINDING,
            (
                f"{table.display_name}: {len(duplicate_groups)} chainage value(s) "
                f"appear on more than one row."
            ),
            evidence_ids, details,
        )
        results.append(result)
        findings.append(Finding(
            finding_id=f"finding_{uuid4().hex}",
            result_id=result.result_id,
            impact_type="Record-Completeness",
            severity=str(rule_config.get("duplicate_severity", "Major")),
            suggested_action=(
                "Confirm whether the repeated chainage rows describe distinct "
                "structures (for example different sides or crossings) or a "
                "duplicated record; reconcile the schedule accordingly."
            ),
            review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
            match_basis={
                "match_status": "NOT_APPLICABLE",
                "basis": "Single-table coverage scan; no cross-document identity match.",
            },
        ))
    else:
        results.append(_coverage_result(
            run, rule_id, rule_version, CheckOutcome.PASS,
            (
                f"{table.display_name}: {len(rows)} chainage rows, "
                f"{sorted_metres[0]}–{sorted_metres[-1]} m, no duplicates; "
                f"{len(ordering_issues)} ordering anomalies."
            ),
            tuple(row.evidence.evidence_id for row in rows), details,
        ))
    if ordering_issues and not duplicate_groups:
        order_result = _coverage_result(
            run, rule_id, rule_version, CheckOutcome.FINDING,
            (
                f"{table.display_name}: {len(ordering_issues)} row(s) are out of "
                "ascending chainage order."
            ),
            tuple(
                row.evidence.evidence_id
                for row in sequence_ordered
                if row.evidence.row_id in {issue["row_id"] for issue in ordering_issues}
            ),
            details,
        )
        results.append(order_result)
        findings.append(Finding(
            finding_id=f"finding_{uuid4().hex}",
            result_id=order_result.result_id,
            impact_type="Record-Consistency",
            severity=str(rule_config.get("ordering_severity", "Advisory")),
            suggested_action=(
                "Confirm whether the out-of-order rows are intentional (for example "
                "a realignment segment) or mis-sequenced records."
            ),
            review_status=ReviewStatus.OPEN,
            match_basis={
                "match_status": "NOT_APPLICABLE",
                "basis": "Single-table coverage scan; no cross-document identity match.",
            },
        ))
    return CoverageOutcome(results=tuple(results), findings=tuple(findings))


def _coverage_result(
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
