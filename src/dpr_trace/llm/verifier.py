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
TABLE_REF_RE = re.compile(r"\b[Tt]able\s+(\d+-\d+)\b", re.IGNORECASE)
FINDING_COUNT_RE = re.compile(r"(\d+)\s+findings?", re.IGNORECASE)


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
