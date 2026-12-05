"""R-ST-01: span-arrangement comparison on identity-confirmed pairs.

Pairs are formed by the shared matcher with `chainage_m` (not the tested
field) as an identity field, so the comparison tests dimensions only where
structure identity is established independently of the value under test.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from dpr_trace.models import CheckOutcome, CheckRun, CheckRunResult


RULE_ID = "R-ST-01"
RULE_VERSION = "1.0.0"


def compare_span(
    run: CheckRun,
    pair: Any,
    rule_config: dict[str, Any],
    citation_issues: dict[str, tuple[str, ...]],
) -> CheckRunResult:
    """Compare the normalized span-arrangement attribute of a matched pair."""
    left, right = pair.left.evidence, pair.right.evidence
    evidence_ids = (left.evidence_id, right.evidence_id)
    details: dict[str, Any] = {
        "match_basis": pair.basis,
        "left_table_id": pair.left.table_id,
        "right_table_id": pair.right.table_id,
    }
    issues = citation_issues.get(left.evidence_id, ()) + citation_issues.get(right.evidence_id, ())
    if issues:
        details["citation_issues"] = list(issues)
        return _not_assessed(run, rule_config, "CITATION_INVALID",
                             "Citation validation failed; the span comparison is not assessed.",
                             evidence_ids, details)

    left_span = pair.left.attributes.get("span_arrangement")
    right_span = pair.right.attributes.get("span_arrangement")
    details.update({
        "tested_field": "span_arrangement",
        "left_span": left_span,
        "right_span": right_span,
        "identity_chainage_m": pair.left.attributes.get("chainage_m"),
    })
    if left_span in (None, "") or right_span in (None, ""):
        return _not_assessed(run, rule_config, "SPAN_ATTRIBUTE_NOT_EXTRACTED",
                             "Span arrangement is not extracted on one or both sides.",
                             evidence_ids, details)

    outcome = CheckOutcome.PASS if left_span == right_span else CheckOutcome.FINDING
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=str(rule_config["rule_id"]),
        rule_id=str(rule_config["rule_id"]),
        rule_version=str(rule_config["version"]),
        outcome=outcome,
        evidence_ids=evidence_ids,
        summary=(
            f"Span arrangement: {left_span} vs {right_span} "
            f"at chainage {pair.left.attributes.get('chainage_m')} m."
        ),
        details=details,
        match_status=pair.status,
    )


def _not_assessed(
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
