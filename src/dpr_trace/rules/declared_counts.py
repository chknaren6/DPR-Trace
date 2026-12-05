"""R-CNT-01: declared inventory counts vs extracted rows and peer summaries.

DPR documents state structure counts in summary tables (for example Main
Report Table 6-8 and Schedule B §7.7). This check verifies that each declared
number is cited from the page it claims, then compares the cited totals with
each other and with the row counts of configured detail tables. Numbers are
never invented: a declared total whose citation cannot be verified on the
configured page is reported NOT_ASSESSED.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import fitz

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
from dpr_trace.provenance import sha256_bytes
from dpr_trace.rules.severity_policy import declared_count_severity


RULE_ID = "R-CNT-01"
RULE_VERSION = "1.0.0"
_LOOKAHEAD_CHARS = 260


@dataclass(frozen=True)
class DeclaredCountOutcome:
    results: tuple[CheckRunResult, ...]
    findings: tuple[Finding, ...]
    evidence: tuple[Evidence, ...]


def assess_declared_count_group(
    run: CheckRun,
    group: dict[str, Any],
    extracted: dict[str, Any],
    source_by_role: dict[str, SourceFile],
    source_content_by_id: dict[str, bytes],
    rule_config: dict[str, Any],
) -> DeclaredCountOutcome:
    """Verify declared totals and compare them against detail row counts."""
    rule_id = str(rule_config.get("rule_id", RULE_ID))
    rule_version = str(rule_config.get("version", RULE_VERSION))
    label = str(group.get("label") or group.get("group_id"))

    declared_records: list[dict[str, Any]] = []
    evidence_records: list[Evidence] = []
    citation_failures: list[str] = []
    for entry in group.get("declared", []):
        source = source_by_role.get(str(entry.get("role")))
        if source is None:
            citation_failures.append(f"{entry.get('count_id')}: unknown role")
            continue
        evidence, issue = _verify_declared_count(
            source, source_content_by_id[source.source_file_id], entry
        )
        if evidence is not None:
            evidence_records.append(evidence)
            declared_records.append({
                "count_id": entry.get("count_id"),
                "display_name": entry.get("display_name"),
                "role": entry.get("role"),
                "page": int(entry.get("page", 0)),
                "declared_total": int(entry.get("declared_total", 0)),
                "verified": True,
                "evidence_id": evidence.evidence_id,
            })
        else:
            declared_records.append({
                "count_id": entry.get("count_id"),
                "display_name": entry.get("display_name"),
                "role": entry.get("role"),
                "page": int(entry.get("page", 0)),
                "declared_total": int(entry.get("declared_total", 0)),
                "verified": False,
            })
            citation_failures.append(f"{entry.get('count_id')}: {issue}")

    detail_counts = {
        table_id: len(extracted[table_id].rows)
        for table_id in group.get("detail_tables", [])
        if table_id in extracted
    }
    detail_by_role: dict[str, int] = {}
    for table_id, count in detail_counts.items():
        role = extracted[table_id].role
        detail_by_role[role] = detail_by_role.get(role, 0) + count

    evidence_ids = tuple(item.evidence_id for item in evidence_records)
    details: dict[str, Any] = {
        "group_id": group.get("group_id"),
        "declared": declared_records,
        "detail_table_counts": detail_counts,
        "detail_counts_by_role": detail_by_role,
    }
    if citation_failures:
        details["citation_issues"] = citation_failures
        return DeclaredCountOutcome(
            results=(CheckRunResult(
                result_id=f"cr_{uuid4().hex}",
                run_id=run.run_id,
                check_id=rule_id,
                rule_id=rule_id,
                rule_version=rule_version,
                outcome=CheckOutcome.NOT_ASSESSED,
                evidence_ids=evidence_ids,
                summary=(
                    f"{label}: declared-count citation could not be verified "
                    f"({len(citation_failures)} issue(s)); comparison not assessed."
                ),
                details=details,
                not_assessed_reason="DECLARED_COUNT_CITATION_INVALID",
            ),),
            findings=(),
            evidence=tuple(evidence_records),
        )

    verified_totals = {item["declared_total"] for item in declared_records}
    compared_numbers = verified_totals | set(detail_by_role.values())
    consistent = len(compared_numbers) <= 1
    declared_text = ", ".join(
        f"{item['display_name']} = {item['declared_total']}"
        for item in declared_records
    )
    detail_text = (
        "; detail rows per source: "
        + ", ".join(f"{role}={count}" for role, count in sorted(detail_by_role.items()))
        if detail_by_role else ""
    )
    if consistent:
        summary = f"{label}: consistent declared counts — {declared_text}{detail_text}."
        outcome = CheckOutcome.PASS
    else:
        summary = f"{label}: declared counts disagree — {declared_text}{detail_text}."
        outcome = CheckOutcome.FINDING

    result = CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=rule_id,
        rule_id=rule_id,
        rule_version=rule_version,
        outcome=outcome,
        evidence_ids=evidence_ids,
        summary=summary,
        details=details,
    )
    findings: tuple[Finding, ...] = ()
    if outcome == CheckOutcome.FINDING:
        findings = (Finding(
            finding_id=f"finding_{uuid4().hex}",
            result_id=result.result_id,
            impact_type="Record-Consistency",
            severity=declared_count_severity(),
            suggested_action=(
                "Confirm the governing structure count against the detailed "
                "schedules and design drawings; reconcile the summary tables in "
                "the disagreeing documents."
            ),
            review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
            match_basis={
                "match_status": "NOT_APPLICABLE",
                "basis": "Declared totals compared across cited summaries and detail rows.",
                "officer_confirmation_required": True,
            },
        ),)
    return DeclaredCountOutcome(
        results=(result,), findings=findings, evidence=tuple(evidence_records)
    )


def _verify_declared_count(
    source: SourceFile, content: bytes, entry: dict[str, Any]
) -> tuple[Evidence | None, str | None]:
    """Verify that the declared total is actually printed near its anchor."""
    page_number = int(entry.get("page", 0))
    anchor = str(entry.get("anchor") or "")
    declared_total = int(entry.get("declared_total", 0))
    declared_text = entry.get("declared_text")
    if not anchor:
        return None, "DECLARED_ANCHOR_MISSING"
    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception:
        return None, "DECLARED_SOURCE_UNREADABLE"
    with document:
        if page_number < 1 or page_number > document.page_count:
            return None, "DECLARED_PAGE_OUT_OF_RANGE"
        page_text = document[page_number - 1].get_text("text")
    collapsed = re.sub(r"\s+", " ", page_text)
    anchor_pattern = re.compile(
        r"(?<![A-Za-z0-9])" + re.escape(re.sub(r"\s+", " ", anchor.strip()))
        + r"(?![A-Za-z0-9])"
    )
    anchor_match = anchor_pattern.search(collapsed)
    if not anchor_match:
        return None, "DECLARED_ANCHOR_NOT_FOUND"
    window = collapsed[anchor_match.end():anchor_match.end() + _LOOKAHEAD_CHARS]
    if declared_text is not None:
        literal = str(declared_text)
        if literal not in window:
            return None, "DECLARED_VALUE_NOT_FOUND"
        raw_value = literal
    else:
        number_pattern = re.compile(
            r"(?<![0-9])0*" + re.escape(str(declared_total)) + r"(?![0-9])"
        )
        number_match = number_pattern.search(window)
        if not number_match:
            return None, "DECLARED_VALUE_NOT_FOUND"
        raw_value = number_match.group(0)
    evidence = Evidence(
        evidence_id=f"ev_{uuid4().hex}",
        evidence_hash=sha256_bytes(raw_value.encode("utf-8")),
        source_file_id=source.source_file_id,
        page=page_number,
        locator=f"declared count after '{anchor}'",
        raw_value=raw_value,
        normalized_value=declared_total,
        unit="count",
        extraction_method="TEXT_LAYER_DECLARED_COUNT",
        extraction_quality=ExtractionQuality.HIGH,
        extraction_quality_reason="Declared total verified on the configured page near its anchor.",
        snippet_text=window[:160],
    )
    return evidence, None
