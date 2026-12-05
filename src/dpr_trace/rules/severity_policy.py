"""Versioned conservative severity policy for the prototype rule pack."""

SEVERITY_POLICY_VERSION = "severity-policy-prototype-v1.0"


def chainage_conflict_severity() -> str:
    """A chainage conflict alone does not establish approval or cost impact."""
    return "PENDING_OFFICER_ASSESSMENT"
