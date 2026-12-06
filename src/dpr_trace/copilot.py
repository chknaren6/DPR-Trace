"""Bounded copilot — answers only from this run's cited records.

The copilot never invents an answer: it searches the run's check results,
findings and evidence register, ranks matches by token overlap and replies
with citations. If nothing in the run matches, it says so. This is a
deliberate design choice for an appraisal tool — every answer is grounded
in stored, hash-verified evidence.
"""

from __future__ import annotations

import re
from typing import Any

_STOPWORDS = {
    "the", "a", "an", "of", "in", "on", "for", "to", "is", "are", "was",
    "what", "which", "how", "many", "show", "me", "all", "any", "and",
    "or", "with", "that", "this", "it", "its", "by", "at", "from",
}

_INTENT_MAP = (
    (("finding", "findings", "discrepanc", "conflict", "mismatch", "issue", "problem", "error"),
     "findings"),
    (("unmatched", "absent", "missing", "not found", "no counterpart", "completeness"),
     "unmatched"),
    (("not assessed", "unassessed", "skipped", "coverage gap"),
     "not_assessed"),
    (("pass", "passed", "consistent", "match"), "pass"),
    (("severity", "critical", "major", "minor", "advisory"), "severity"),
    (("chainage", "chainages", "km", "location"), "chainage"),
    (("span", "spans", "dimension"), "span"),
    (("boq", "cost", "amount", "rate", "quantity", "estimate", "total"),
     "boq"),
)


def answer_question(
    question: str,
    results: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    evidence_by_id: dict[str, dict[str, Any]],
    result_by_id: dict[str, dict[str, Any]],
    source_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Rank run records relevant to the question; cite each used record."""
    tokens = {
        token for token in re.findall(r"[a-z0-9+./-]+", question.casefold())
        if token not in _STOPWORDS and len(token) > 1
    }
    intents = {
        intent for keywords, intent in _INTENT_MAP
        if any(keyword in question.casefold() for keyword in keywords)
    }

    answers: list[dict[str, Any]] = []
    for result in results:
        score = _score_result(result, tokens, intents)
        if score <= 0:
            continue
        citations = []
        for evidence_id in result.get("evidence_ids", []):
            item = evidence_by_id.get(evidence_id)
            if not item:
                continue
            source = source_by_id.get(item.get("source_file_id"), {})
            citations.append({
                "file": source.get("file_name", "unknown"),
                "page": item.get("page"),
                "locator": item.get("locator"),
                "value": item.get("raw_value"),
            })
        answers.append({
            "kind": "check",
            "score": score,
            "label": f"{result['rule_id']} · {result['outcome']}",
            "text": result.get("summary", ""),
            "result_id": result["result_id"],
            "table_id": (result.get("details") or {}).get("counterpart_table_id"),
            "citations": citations,
        })
    for finding in findings:
        text = f"{finding.get('impact_type', '')} {finding.get('severity', '')} {finding.get('suggested_action', '')}"
        score = _token_score(text, tokens)
        if "findings" in intents or "severity" in intents:
            score += 2
        result = result_by_id.get(finding["result_id"])
        if result is not None:
            score += _token_score(result.get("summary", ""), tokens)
        if score <= 0:
            continue
        answers.append({
            "kind": "finding",
            "score": score,
            "label": (
                f"Finding · {finding.get('severity')} · "
                f"{finding.get('impact_type')}"
            ),
            "text": (
                f"{result.get('summary', '') if result else ''} "
                f"Suggested action: {finding.get('suggested_action')}"
            ).strip(),
            "finding_id": finding["finding_id"],
            "result_id": finding["result_id"],
            "table_id": ((result or {}).get("details") or {}).get(
                "counterpart_table_id"
            ),
            "citations": [],
        })

    answers.sort(key=lambda item: item["score"], reverse=True)
    top = answers[:8]
    if not top:
        return {
            "answer": (
                "Not in evidence — no cited record in this run matches the "
                "question. The copilot only answers from stored evidence and "
                "check results."
            ),
            "entries": [],
        }
    header = (
        f"{len(top)} cited record(s) in this run match the question. "
        "Each entry lists its citations; nothing here is inferred."
    )
    return {"answer": header, "entries": top}


def _score_result(
    result: dict[str, Any], tokens: set[str], intents: set[str]
) -> int:
    score = _token_score(
        f"{result.get('summary', '')} {result.get('rule_id', '')} "
        f"{result.get('details', {})}",
        tokens,
    )
    outcome = result.get("outcome")
    rule_id = str(result.get("rule_id", ""))
    if "findings" in intents and outcome == "FINDING":
        score += 3
    if "unmatched" in intents and result.get("match_status") == "UNMATCHED":
        score += 3
    if "not_assessed" in intents and outcome == "NOT_ASSESSED":
        score += 3
    if "pass" in intents and outcome == "PASS":
        score += 1
    if "chainage" in intents and rule_id in ("R-CH-01", "R-PR-01", "R-COV-01"):
        score += 2
    if "span" in intents and rule_id == "R-ST-01":
        score += 3
    if "boq" in intents and rule_id.startswith("R-BOQ"):
        score += 3
    if "severity" in intents and outcome == "FINDING":
        score += 2
    return score


def _token_score(text: str, tokens: set[str]) -> int:
    if not tokens:
        return 0
    folded = str(text).casefold()
    return sum(1 for token in tokens if token in folded)
