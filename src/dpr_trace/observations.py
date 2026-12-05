"""Structured observation drafting from verified findings.

Every sentence in a drafted observation is assembled only from stored
evidence fields (file name, page, locator, raw value) and the recorded
result/finding fields — the generator cannot state a number that is not in
evidence. Where an officer-facing sentence cannot be grounded, the section
is marked 'requires officer input' instead of being fabricated.
"""

from __future__ import annotations

from typing import Any


def draft_observation(
    finding: dict[str, Any],
    result: dict[str, Any],
    linked_evidence: list[dict[str, Any]],
    source_by_id: dict[str, dict[str, Any]],
) -> dict[str, str]:
    """Build a structured observation record for one finding."""
    citations = []
    for item in linked_evidence:
        source = source_by_id.get(item.get("source_file_id"), {})
        file_name = source.get("file_name", item.get("source_file_id", "unknown source"))
        if item.get("worksheet_name"):
            location = f"worksheet {item['worksheet_name']}, cell {item.get('cell_ref')}"
        else:
            location = f"p.{item.get('page')}, {item.get('locator')}"
        citations.append(f"{file_name} — {location}: {item.get('raw_value')}")
    evidence_text = (
        "; ".join(citations)
        if citations
        else "Requires officer input — no linked evidence records."
    )
    deficiency = result.get("summary", "").rstrip(".")
    observation_text = (
        f"Deficiency: {deficiency}. "
        f"Evidence: {evidence_text}. "
        f"Check: {result.get('rule_id')} v{result.get('rule_version')} "
        f"(match status: {result.get('match_status') or 'not applicable'}). "
        f"Severity: {finding.get('severity')} — impact type "
        f"{finding.get('impact_type')}. "
        f"Suggested compliance action: {finding.get('suggested_action')}"
    )
    return {
        "deficiency": deficiency or "Requires officer input.",
        "evidence": evidence_text,
        "rule": f"{result.get('rule_id')} v{result.get('rule_version')}",
        "severity": str(finding.get("severity")),
        "impact_type": str(finding.get("impact_type")),
        "suggested_action": str(finding.get("suggested_action")),
        "observation_text": observation_text,
        "draft_basis": "Template draft assembled only from cited evidence records.",
    }
