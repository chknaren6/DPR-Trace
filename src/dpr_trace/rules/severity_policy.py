"""Versioned conservative severity policy for the prototype rule pack."""

SEVERITY_POLICY_VERSION = "severity-policy-prototype-v2.0"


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


def stated_total_severity(delta_paise: int, cap_paise: int) -> str:
    """Materiality tier for a stated-total recalculation gap.

    A nonzero delta at or below ``cap_paise`` (from the rule pack's
    ``materiality_cap_paise`` — a prototype-owned, officer-configurable
    bound, not an NHAI threshold) is a rounding-scale inconsistency →
    Minor. Above the cap the estimate total is misstated → Major.
    """
    return "Minor" if int(delta_paise) <= int(cap_paise) else "Major"
