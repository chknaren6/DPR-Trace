"""Versioned conservative severity policy for the prototype rule pack."""

from decimal import Decimal

SEVERITY_POLICY_VERSION = "severity-policy-prototype-v2.0"

# A stated-vs-recomputed total delta at or below this absolute cap is a
# rounding-scale inconsistency (Minor); above it the estimate total is
# misstated (Major). Generic bound, documented in
# severity_policy_prototype_v2.0.md — not tuned to any sample value.
STATED_TOTAL_MINOR_DELTA_CAP = Decimal("1.00")


def chainage_conflict_severity() -> str:
    """A chainage conflict alone does not establish approval or cost impact."""
    return "PENDING_OFFICER_ASSESSMENT"


def boq_arithmetic_severity() -> str:
    """A quantity × rate ≠ amount mismatch is a direct cost-figure error."""
    return "Major"


def declared_count_severity() -> str:
    """A declared inventory count that disagrees with rows or a peer summary
    misstates the project scope and its downstream quantities."""
    return "Major"


def unmatched_structure_severity() -> str:
    """A row present in one schedule and absent from its counterpart is a
    completeness gap in the project record."""
    return "Major"


def span_conflict_severity() -> str:
    """A span-arrangement disagreement is a dimension discrepancy on a
    confirmed structure pair."""
    return "Major"


def coverage_ordering_severity() -> str:
    """Out-of-order rows may be intentional (realignment segments)."""
    return "Advisory"


def duplicate_chainage_severity() -> str:
    """Repeated chainage rows can be legitimate (dual carriageway sides); the
    officer decides, but the ambiguity merits review."""
    return "Major"


def stated_total_severity(abs_delta: Decimal) -> str:
    """Materiality tier for a stated-total recalculation gap.

    A delta beyond the amount cell's displayed precision but at or below
    STATED_TOTAL_MINOR_DELTA_CAP is a rounding-scale inconsistency → Minor.
    Larger deltas misstate the estimate total → Major.
    """
    return "Minor" if abs_delta <= STATED_TOTAL_MINOR_DELTA_CAP else "Major"
