"""Verified LLM narration surfaces — provider → verifier → UI, always.

Three surfaces share one rule: retrieval and numbers are computed
deterministically, the provider only rephrases, and every generated
sentence passes ``verifier.sanitize_narration`` before display. A claim
without cited evidence is stripped; verdict or governing-value language
is replaced by the officer-decides sentinel. Nothing here can create a
finding, change a count or pick a governing value.
"""

from __future__ import annotations

import json
import re
from typing import Any

from dpr_trace.env import llm_status
from dpr_trace.llm.providers import DeterministicProvider, get_provider
from dpr_trace.llm.verifier import CHAINAGE_RE, sanitize_narration

_NUMBER_RE = re.compile(r"\d+")


def _numbers_in(*values: Any) -> set[int]:
    """Every integer literal present in the inputs is a legitimate claim —
    the narration may restate computed numbers but never invent one."""
    out: set[int] = set()
    for value in values:
        out |= {int(match) for match in _NUMBER_RE.findall(str(value))}
    return out


def _chainages_in(*values: Any) -> set[str]:
    out: set[str] = set()
    for value in values:
        out |= set(CHAINAGE_RE.findall(str(value)))
    return out


def _narrate(
    prompt: str,
    evidence: dict[str, Any],
    fallback_text: str,
    provider: Any = None,
    badge: str | None = None,
) -> dict[str, Any]:
    """One provider call, one verifier pass — the only path to LLM text.

    Returns ``text`` (what the UI may show), ``raw`` (unfiltered provider
    output for the verified-vs-raw toggle), ``blocked_claims`` and a
    ``badge`` disclosing who wrote the text. Deterministic provider or any
    failure → the computed fallback text with an honest badge, never a
    silent template dressed as LLM output.
    """
    if provider is None:
        provider, badge = get_provider()
    badge = badge or ""
    if isinstance(provider, DeterministicProvider):
        reason = llm_status().get("error") or "no LLM provider active"
        return {
            "text": fallback_text,
            "raw": None,
            "blocked_claims": [],
            "badge": badge or f"Deterministic narration — {reason}",
            "provider": provider.name,
            "used_llm": False,
        }
    try:
        raw = provider.complete(prompt)
    except Exception as exc:
        return {
            "text": fallback_text,
            "raw": None,
            "blocked_claims": [f"provider call failed: {exc}"],
            "badge": f"Deterministic narration — {provider.name} call failed ({exc})",
            "provider": provider.name,
            "used_llm": False,
        }
    if not raw:
        return {
            "text": fallback_text,
            "raw": None,
            "blocked_claims": ["provider returned empty narration"],
            "badge": (
                f"Deterministic narration — {provider.name} returned "
                "nothing; deterministic draft shown"
            ),
            "provider": provider.name,
            "used_llm": False,
        }
    result = sanitize_narration(raw, evidence)
    if result["empty"]:
        return {
            "text": fallback_text,
            "raw": raw,
            "blocked_claims": result["blocked_claims"],
            "badge": (
                "Deterministic narration — LLM draft fully blocked by "
                "verifier; deterministic text shown"
            ),
            "provider": provider.name,
            "used_llm": False,
        }
    return {
        "text": result["verified_text"],
        "raw": raw,
        "blocked_claims": result["blocked_claims"],
        "badge": badge,
        "provider": provider.name,
        "used_llm": True,
    }


def narrate_deviation_brief(
    analysis: dict[str, Any], provider: Any = None
) -> dict[str, Any]:
    """Executive brief — rephrase the computed grouping, add nothing.

    Chainages are banned outright here (``allowed_chainages`` is empty):
    the brief talks about patterns and counts, never locations.
    """
    deterministic_text = analysis["brief"]
    groups = analysis.get("groups", [])
    prompt = (
        "You are a narration assistant. Rephrase this computed grouping "
        "in 2 sentences. Do not add numbers. Do not add chainages. Do not "
        "pick a governing value. Use only the given finding_ids.\n\n"
        f"Computed brief (preserve every figure verbatim):\n"
        f"{deterministic_text}\n\n"
        f"Groups: {json.dumps(groups, default=str)}"
    )
    evidence = {
        "allowed_chainages": [],
        "allowed_finding_ids": [
            fid for group in groups for fid in group.get("finding_ids", [])
        ],
        "allowed_table_ids": [],
        "allowed_counts": _numbers_in(deterministic_text)
        | {int(group.get("count", 0)) for group in groups},
        "allowed_values": [],
    }
    return _narrate(prompt, evidence, deterministic_text, provider)


def answer_question(
    question: str,
    chunks: list[dict[str, Any]],
    fallback_text: str,
    provider: Any = None,
) -> dict[str, Any]:
    """Copilot answer — LLM rephrases retrieved chunks, citations are
    returned from the chunks (deterministic retrieval), never parsed out
    of the generated text."""
    serialised = json.dumps(chunks, default=str)
    prompt = (
        "Answer only from the evidence below. Cite every claim as "
        "[locator, p.page]. If the answer is not in the evidence, say "
        "\"Not in evidence\". Do not guess. Do not add chainages or "
        "numbers that are not in the evidence. Never state which value "
        "governs — where two values disagree, present both and say the "
        "officer decides.\n\n"
        f"Question: {question}\n\nEvidence: {serialised}"
    )
    citations = [
        citation
        for chunk in chunks
        for citation in chunk.get("citations", [])
    ]
    evidence = {
        "allowed_chainages": _chainages_in(
            chunks,
            [c.get("value") for c in citations],
            [c.get("locator") for c in citations],
        ),
        "allowed_finding_ids": [
            chunk["finding_id"] for chunk in chunks if chunk.get("finding_id")
        ],
        "allowed_table_ids": [
            chunk["table_id"] for chunk in chunks if chunk.get("table_id")
        ]
        + [c.get("locator") for c in citations],
        "allowed_counts": list(_numbers_in(chunks)),
        "allowed_values": [c.get("value") for c in citations],
    }
    result = _narrate(prompt, evidence, fallback_text, provider)
    result["citations"] = citations
    return result


def narrate_fix_preview(
    group: dict[str, Any], provider: Any = None
) -> dict[str, Any]:
    """Fix-preview narration — describe both options, never choose."""
    rows = group.get("fix_preview", [])
    deterministic_text = (
        f"{group['label']} — {group['count']} finding(s). "
        f"Fix: {group['fix_text']}"
    )
    prompt = (
        "Describe the fix options below for an appraisal officer in "
        "1-2 sentences. Show every option; do not say which is correct "
        "and do not pick a governing value — say the officer confirms "
        "it. Use only the values given.\n\n"
        f"Pattern: {group['label']} ({group['count']} findings)\n"
        f"Computed fix: {group['fix_text']}\n"
        f"Options: {json.dumps(rows, default=str)}"
    )
    evidence = {
        "allowed_chainages": _chainages_in(
            rows, group.get("fix_text"), group.get("example_summary")
        ),
        "allowed_finding_ids": group.get("finding_ids", []),
        "allowed_table_ids": [row.get("Location") for row in rows],
        "allowed_counts": _numbers_in(
            rows, group.get("fix_text"), group.get("count", 0)
        ),
        "allowed_values": [
            value
            for row in rows
            for value in (row.get("Current"), row.get("Proposed"))
        ],
    }
    return _narrate(prompt, evidence, deterministic_text, provider)
