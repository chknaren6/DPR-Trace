"""R-CH-01: cross-document chainage comparison."""

from uuid import uuid4

from dpr_trace.models import (
    CheckOutcome,
    CheckRunResult,
    ExtractionQuality,
    Evidence,
    MatchStatus,
)
from dpr_trace.normalization import normalize_chainage


RULE_ID = "R-CH-01"
RULE_VERSION = "1.0.0"


def compare_chainage(
    run_id: str,
    left: Evidence,
    right: Evidence,
    match_status: MatchStatus,
    match_basis: dict[str, object],
    citation_issues: tuple[str, ...] = (),
) -> CheckRunResult:
    """Compare two cited chainages; matching itself is supplied by a separate layer."""
    evidence_ids = (left.evidence_id, right.evidence_id)
    details: dict[str, object] = {"match_basis": match_basis}

    if len(evidence_ids) != 2:
        return _not_assessed(run_id, evidence_ids, details, "EVIDENCE_CARDINALITY")
    if citation_issues:
        details["citation_issues"] = list(citation_issues)
        return _not_assessed(run_id, evidence_ids, details, "CITATION_INVALID")
    if match_status == MatchStatus.UNMATCHED:
        return _not_assessed(run_id, evidence_ids, details, "NO_MATCH_CANDIDATE")
    if (
        left.extraction_quality == ExtractionQuality.LOW
        or right.extraction_quality == ExtractionQuality.LOW
    ):
        return _not_assessed(run_id, evidence_ids, details, "LOW_EXTRACTION_QUALITY")

    try:
        left_value = normalize_chainage(left.raw_value)
        right_value = normalize_chainage(right.raw_value)
    except ValueError as exc:
        details["normalization_error"] = str(exc)
        return _not_assessed(run_id, evidence_ids, details, "CHAINAGE_PARSE_FAILED")

    delta = abs(left_value.metres - right_value.metres)
    details.update(
        {
            "left_metres": left_value.metres,
            "right_metres": right_value.metres,
            "delta_metres": delta,
            "normalization_rule": left_value.rule_id,
        }
    )
    outcome = CheckOutcome.PASS if delta == 0 else CheckOutcome.FINDING
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run_id,
        check_id=RULE_ID,
        rule_id=RULE_ID,
        rule_version=RULE_VERSION,
        outcome=outcome,
        evidence_ids=evidence_ids,
        summary=f"Chainage delta: {delta} m.",
        details=details,
        match_status=match_status,
        not_assessed_reason=None,
    )


def _not_assessed(
    run_id: str,
    evidence_ids: tuple[str, ...],
    details: dict[str, object],
    reason: str,
) -> CheckRunResult:
    return CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run_id,
        check_id=RULE_ID,
        rule_id=RULE_ID,
        rule_version=RULE_VERSION,
        outcome=CheckOutcome.NOT_ASSESSED,
        evidence_ids=evidence_ids,
        summary=f"R-CH-01 not assessed: {reason}.",
        details=details,
        match_status=None,
        not_assessed_reason=reason,
    )
