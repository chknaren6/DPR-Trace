"""Verifier for narrated deviation text.

A narration may rephrase but must not add claims: every chainage literal,
finding ID, table reference and finding count it mentions must exist in
the run's own evidence and scope. A failed narration is discarded and the
deterministic draft is shown instead.
"""

from __future__ import annotations

import re
from typing import Any

CHAINAGE_RE = re.compile(r"\b\d{1,3}\+\d{3}\b")
FINDING_ID_RE = re.compile(r"finding_[0-9a-f]{8,}\b")
SHORT_FINDING_ID_RE = re.compile(r"\bF-\d{1,4}\b")
TABLE_REF_RE = re.compile(r"\b[Tt]able\s+(\d+-\d+)\b", re.IGNORECASE)
FINDING_COUNT_RE = re.compile(r"(\d+)\s+findings?", re.IGNORECASE)
COUNT_CLAIM_RE = re.compile(
    r"(\d+)\s+(findings?|checks?|records?|rows?|patterns?|gaps?|"
    r"structures?|findings?\s+covered)",
    re.IGNORECASE,
)
# Any sentence where the model assigns an outcome or picks a governing
# value is replaced outright — the LLM never decides.
VERDICT_RE = re.compile(
    r"("
    r"governing\s+(value\s+)?is|"
    r"the\s+correct\s+value\s+is|"
    r"should\s+use\b|"
    r"use\s+\d{1,3}\+\d{3}\s+as\b|"
    r"mark\s+(this|it|them|these)\s+as|"
    r"this\s+(is|should\s+be)\s+a?\s*(PASS|FAIL|FINDING|NOT[_ ]ASSESSED)|"
    r"\bthis\s+check\s+(passes|fails)"
    r")",
    re.IGNORECASE,
)
# A bare outcome token with no numbers in the sentence is a verdict claim,
# not a count ("133 PASS" is fine; "the check is a PASS" is not).
BARE_VERDICT_RE = re.compile(r"\b(PASS|FAIL|NOT_ASSESSED|FINDING)\b")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

_OFFICER_SENTINEL = (
    "Officer to decide — governing value to be confirmed by officer."
)


def _format_chainage(raw: str | None, normalized: Any) -> set[str]:
    out = set()
    if raw:
        match = CHAINAGE_RE.search(str(raw))
        if match:
            out.add(match.group(0))
    if normalized is not None:
        try:
            metres = int(normalized)
            out.add(f"{metres // 1000}+{metres % 1000:03d}")
        except (TypeError, ValueError):
            pass
    return out


def verify_narration(
    text: str,
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> list[str]:
    """Return a list of problems; empty list means the narration is clean.

    ``context`` is the same dict the provider received — the authoritative
    ``deterministic_text`` inside it defines which subset counts (e.g. a
    group's size) are legitimate; any count absent from it is a fabrication.
    """
    problems: list[str] = []
    if not text:
        return ["empty narration"]

    known_chainages: set[str] = set()
    for item in package["evidence"]:
        known_chainages |= _format_chainage(
            item.get("raw_value"), item.get("normalized_value")
        )
    for chainage in CHAINAGE_RE.findall(text):
        if chainage not in known_chainages:
            problems.append(f"chainage {chainage} not found in run evidence")

    known_findings = {f["finding_id"] for f in package["findings"]}
    for finding_id in FINDING_ID_RE.findall(text):
        if finding_id not in known_findings:
            problems.append(f"finding id {finding_id} not in this run")

    scope_labels = {
        str(table.get("locator_label") or "")
        for table in scope_manifest.get("tables", [])
    } | {
        str(table.get("display_name") or "")
        for table in scope_manifest.get("tables", [])
    }
    scope_blob = " ".join(scope_labels)
    for number in TABLE_REF_RE.findall(text):
        if f"Table {number}" not in scope_blob:
            problems.append(f"table reference {number} not in configured scope")

    actual_findings = len(package["findings"])
    allowed_counts = {actual_findings}
    if context:
        allowed_counts |= {
            int(count)
            for count in FINDING_COUNT_RE.findall(
                str(context.get("deterministic_text") or "")
            )
        }
    for count in FINDING_COUNT_RE.findall(text):
        if int(count) not in allowed_counts:
            problems.append(
                f"narrated count {count} findings but run has {actual_findings} "
                f"(allowed: {sorted(allowed_counts)})"
            )

    return problems


def _table_number(label: str) -> str | None:
    match = TABLE_REF_RE.search(str(label))
    return match.group(1) if match else (str(label) if re.fullmatch(r"\d+-\d+", str(label)) else None)


def sanitize_narration(
    llm_text: str, evidence: dict[str, Any]
) -> dict[str, Any]:
    """Sentence-level filter for LLM output — the mandatory display gate.

    ``evidence`` is an allowlist dict built from run data:

    - ``allowed_chainages``: e.g. ``["123+456"]``
    - ``allowed_finding_ids``: e.g. ``["finding_ab12cd34", "F-01"]``
    - ``allowed_table_ids``: e.g. ``["Table 7-20", "7-20"]``
    - ``allowed_counts``: finding/row counts the narration may state
    - ``allowed_values``: raw values (declared totals, amounts) — their
      integer parts are also legitimate count claims

    A sentence that invents a chainage, finding ID, table reference or
    count is removed; a sentence that assigns a verdict or picks a
    governing value is replaced by the officer-decides sentinel. Returns
    ``verified_text`` (filtered text + verification footer),
    ``blocked_claims`` (human-readable reasons) and ``passed``.
    """
    allowed_chainages = {str(c) for c in evidence.get("allowed_chainages", [])}
    allowed_findings = {
        str(f).casefold() for f in evidence.get("allowed_finding_ids", [])
    }
    allowed_tables = {
        number
        for label in evidence.get("allowed_table_ids", [])
        for number in [_table_number(str(label))]
        if number
    }
    allowed_counts: set[int] = set()
    for value in evidence.get("allowed_counts", []):
        try:
            allowed_counts.add(int(value))
        except (TypeError, ValueError):
            continue
    for value in evidence.get("allowed_values", []):
        try:
            allowed_counts.add(int(str(value)))
        except (TypeError, ValueError):
            continue

    blocked: list[str] = []
    kept: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(llm_text or ""):
        sentence = sentence.strip()
        if not sentence:
            continue
        claims: list[str] = []
        if VERDICT_RE.search(sentence) or (
            BARE_VERDICT_RE.search(sentence)
            and not re.search(r"\d", sentence)
        ):
            claims.append(
                f"LLM tried to decide verdict: {sentence[:120]}"
            )
        for chainage in CHAINAGE_RE.findall(sentence):
            if chainage not in allowed_chainages:
                claims.append(f"Invented chainage {chainage}")
        for finding_id in FINDING_ID_RE.findall(sentence):
            if finding_id.casefold() not in allowed_findings:
                claims.append(f"Invented finding id {finding_id}")
        for finding_id in SHORT_FINDING_ID_RE.findall(sentence):
            if finding_id.casefold() not in allowed_findings:
                claims.append(f"Invented finding id {finding_id}")
        for number in TABLE_REF_RE.findall(sentence):
            if number not in allowed_tables:
                claims.append(f"Invented table reference Table {number}")
        for count in COUNT_CLAIM_RE.findall(sentence):
            if int(count[0]) not in allowed_counts:
                claims.append(f"Invented count {count[0]} {count[1]}")
        if not claims:
            kept.append(sentence)
            continue
        blocked.extend(claims)
        if any(c.startswith("LLM tried") for c in claims) and not any(
            c.startswith("Invented") for c in claims
        ):
            kept.append(_OFFICER_SENTINEL)

    verified = " ".join(kept).strip()
    footer = f"Verified against evidence. Blocked claims: {len(blocked)}"
    verified_text = f"{verified}\n\n— {footer}" if verified else f"— {footer}"
    return {
        "verified_text": verified_text,
        "blocked_claims": blocked,
        "passed": not blocked,
        "empty": not kept,
    }
