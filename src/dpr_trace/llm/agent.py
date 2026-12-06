"""Bounded deviation agent — three tools, one narrator, one verifier.

The agent can read findings, evidence and coverage from the run package.
It cannot create findings, change outcomes, or touch the database. Its
narration must pass ``verifier.verify_narration`` or the deterministic
draft is shown instead — the LLM rephrases, it never decides.
"""

from __future__ import annotations

from typing import Any

from .providers import DeterministicProvider, get_provider
from .verifier import verify_narration


class DeviationAgent:
    """Read-only tools over a run package plus a verified narrator."""

    def __init__(
        self, package: dict[str, Any], scope_manifest: dict[str, Any]
    ) -> None:
        self._package = package
        self._scope = scope_manifest
        self._evidence_by_id = {e["evidence_id"]: e for e in package["evidence"]}
        self._result_by_id = {r["result_id"]: r for r in package["check_results"]}

    # --- the only three tools the agent may call -------------------------

    def get_findings(self) -> list[dict[str, Any]]:
        return [
            {
                "finding_id": f["finding_id"],
                "rule_id": f["rule_id"],
                "severity": f["severity"],
                "impact_type": f["impact_type"],
                "summary": self._result_by_id.get(f["result_id"], {}).get("summary"),
                "evidence_ids": f.get("evidence_ids", []),
            }
            for f in self._package["findings"]
        ]

    def get_evidence(self, finding_id: str) -> list[dict[str, Any]]:
        for finding in self._package["findings"]:
            if finding["finding_id"] == finding_id:
                return [
                    self._evidence_by_id[eid]
                    for eid in finding.get("evidence_ids", [])
                    if eid in self._evidence_by_id
                ]
        return []

    def get_coverage(self) -> dict[str, Any]:
        per_rule: dict[str, dict[str, int]] = {}
        totals = {"PASS": 0, "FINDING": 0, "NOT_ASSESSED": 0}
        for result in self._package["check_results"]:
            slot = per_rule.setdefault(
                result["check_id"], {"PASS": 0, "FINDING": 0, "NOT_ASSESSED": 0}
            )
            slot[result["outcome"]] += 1
            totals[result["outcome"]] += 1
        return {"totals": totals, "per_rule": per_rule}

    # --- narration --------------------------------------------------------

    def narrate(
        self, task: str, deterministic_text: str, context: dict[str, Any]
    ) -> tuple[str, str, list[str]]:
        """Return (text, badge, problems).

        The chosen provider rephrases the deterministic draft; the verifier
        checks every claim. On failure the deterministic draft is returned
        with a badge explaining the block.
        """
        provider, badge = get_provider()
        context = dict(context, deterministic_text=deterministic_text)
        if isinstance(provider, DeterministicProvider):
            return deterministic_text, badge, []
        draft = provider.narrate(task, context)
        if not draft:
            return (
                deterministic_text,
                f"{badge} — provider returned nothing, deterministic draft shown",
                ["provider returned empty narration"],
            )
        problems = verify_narration(draft, self._package, self._scope, context)
        if problems:
            return (
                deterministic_text,
                "Deterministic narration — LLM draft blocked by verifier",
                problems,
            )
        return draft, badge, []
