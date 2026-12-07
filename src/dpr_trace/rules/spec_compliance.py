"""R-CODE-01: cited design-parameter values vs codified clause limits.

Specification compliance is only checked where the parameter value can be
cited from the configured page (the value text must appear near its anchor —
numbers are never invented or re-derived). The cited value is compared
against the limit stated in the scope manifest, and the governing clause
reference (code, version, section, exact text) is attached to the result so
an officer can defend the finding. Values that cannot be cited produce
NOT_ASSESSED, never a guessed verdict.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

import fitz

from dpr_trace.models import (
    CheckOutcome,
    CheckRun,
    CheckRunResult,
    Evidence,
    ExtractionQuality,
    Finding,
    ReviewStatus,
    SourceFile,
)
from dpr_trace.provenance import sha256_bytes


RULE_ID = "R-CODE-01"
RULE_VERSION = "1.0.0"
_LOOKAHEAD_CHARS = 160


@dataclass(frozen=True)
class SpecCheckOutcome:
    results: tuple[CheckRunResult, ...]
    findings: tuple[Finding, ...]
    evidence: tuple[Evidence, ...]


def assess_spec_check(
    run: CheckRun,
    spec: dict[str, Any],
    source: SourceFile,
    content: bytes,
    rule_config: dict[str, Any],
) -> SpecCheckOutcome:
    """Cite a design parameter near its anchor and test it against a limit."""
    rule_id = str(rule_config.get("rule_id", RULE_ID))
    rule_version = str(rule_config.get("version", RULE_VERSION))
    check_id = str(spec.get("check_id") or rule_id)
    label = str(spec.get("label") or spec.get("parameter") or check_id)
    clause = spec.get("clause") or {}

    def _na(reason: str, summary: str, extra: dict[str, Any] | None = None) -> SpecCheckOutcome:
        return SpecCheckOutcome(
            results=(CheckRunResult(
                result_id=f"cr_{uuid4().hex}",
                run_id=run.run_id,
                check_id=check_id,
                rule_id=rule_id,
                rule_version=rule_version,
                outcome=CheckOutcome.NOT_ASSESSED,
                evidence_ids=(),
                summary=f"{label}: NOT_ASSESSED — {summary}",
                details={
                    "spec_check": True,
                    "parameter": spec.get("parameter"),
                    "clause": clause,
                    **(extra or {}),
                },
                not_assessed_reason=reason,
            ),),
            findings=(),
            evidence=(),
        )

    evidence, issue, value = _cite_parameter(source, content, spec)
    if evidence is None or value is None:
        return _na(issue or "SPEC_VALUE_NOT_CITED",
                   f"parameter value could not be cited near its anchor on "
                   f"{source.file_name} p.{spec.get('page')}")

    comparator = str(spec.get("comparator") or "")
    limits = [Decimal(str(v)) for v in spec.get("limit", [])]
    compliant, limit_text = _compare(value, comparator, limits)
    if compliant is None:
        return _na("SPEC_LIMIT_INVALID",
                   f"unusable comparator/limit ({comparator} {limits})",
                   {"cited_value": str(value)})

    details: dict[str, Any] = {
        "spec_check": True,
        "parameter": spec.get("parameter"),
        "cited_value": str(value),
        "unit": spec.get("unit"),
        "comparator": comparator,
        "limit": limit_text,
        "clause": clause,
        "basis": "Value cited from the configured page near its anchor; "
                 "compared against the codified limit stated in the scope manifest.",
    }
    evidence_ids = (evidence.evidence_id,)
    if compliant:
        return SpecCheckOutcome(
            results=(CheckRunResult(
                result_id=f"cr_{uuid4().hex}",
                run_id=run.run_id,
                check_id=check_id,
                rule_id=rule_id,
                rule_version=rule_version,
                outcome=CheckOutcome.PASS,
                evidence_ids=evidence_ids,
                summary=(
                    f"{label}: {spec.get('parameter')} {value} {spec.get('unit') or ''} "
                    f"complies with {limit_text} ({clause.get('code', 'unreferenced clause')})."
                ).replace("  ", " "),
                details=details,
            ),),
            findings=(),
            evidence=(evidence,),
        )

    result = CheckRunResult(
        result_id=f"cr_{uuid4().hex}",
        run_id=run.run_id,
        check_id=check_id,
        rule_id=rule_id,
        rule_version=rule_version,
        outcome=CheckOutcome.FINDING,
        evidence_ids=evidence_ids,
        summary=(
            f"{label}: {spec.get('parameter')} {value} {spec.get('unit') or ''} "
            f"violates {limit_text} ({clause.get('code', 'unreferenced clause')})."
        ).replace("  ", " "),
        details=details,
    )
    return SpecCheckOutcome(
        results=(result,),
        findings=(Finding(
            finding_id=f"finding_{uuid4().hex}",
            result_id=result.result_id,
            impact_type="Spec-Compliance",
            severity=str(spec.get("severity") or "Major"),
            suggested_action=(
                f"Confirm the governing value with the design team; the cited "
                f"parameter breaches {clause.get('code', 'the configured clause')} "
                f"({clause.get('section', 'section unrecorded')}): "
                f"{clause.get('text', 'clause text not supplied')}."
            ),
            review_status=ReviewStatus.NEEDS_OFFICER_RESOLUTION,
            match_basis={
                "match_status": "NOT_APPLICABLE",
                "basis": "Cited parameter tested against codified clause limit.",
                "officer_confirmation_required": True,
            },
        ),),
        evidence=(evidence,),
    )


def _compare(
    value: Decimal, comparator: str, limits: list[Decimal]
) -> tuple[bool | None, str]:
    if comparator == "gte" and len(limits) == 1:
        return value >= limits[0], f"minimum {limits[0]}"
    if comparator == "lte" and len(limits) == 1:
        return value <= limits[0], f"maximum {limits[0]}"
    if comparator == "eq" and len(limits) == 1:
        return value == limits[0], f"required {limits[0]}"
    if comparator == "between" and len(limits) == 2:
        return limits[0] <= value <= limits[1], f"range {limits[0]}–{limits[1]}"
    return None, f"{comparator} {limits}"


def _cite_parameter(
    source: SourceFile, content: bytes, spec: dict[str, Any]
) -> tuple[Evidence | None, str | None, Decimal | None]:
    """Verify the parameter value is printed near its anchor on the page."""
    page_number = int(spec.get("page", 0))
    anchor = str(spec.get("anchor") or "")
    if not anchor:
        return None, "SPEC_ANCHOR_MISSING", None
    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception:
        return None, "SPEC_SOURCE_UNREADABLE", None
    with document:
        if page_number < 1 or page_number > document.page_count:
            return None, "SPEC_PAGE_OUT_OF_RANGE", None
        page_text = document[page_number - 1].get_text("text")
    collapsed = re.sub(r"\s+", " ", page_text)
    anchor_pattern = re.compile(
        r"(?<![A-Za-z0-9])" + re.escape(re.sub(r"\s+", " ", anchor.strip()))
        + r"(?![A-Za-z0-9])"
    )
    anchor_match = anchor_pattern.search(collapsed)
    if not anchor_match:
        return None, "SPEC_ANCHOR_NOT_FOUND", None
    window = collapsed[anchor_match.end():anchor_match.end() + _LOOKAHEAD_CHARS]
    number_match = re.search(r"(?<![0-9.])\d+(?:\.\d+)?(?![0-9.])", window)
    if not number_match:
        return None, "SPEC_VALUE_NOT_FOUND", None
    raw_value = number_match.group(0)
    try:
        value = Decimal(raw_value)
    except InvalidOperation:
        return None, "SPEC_VALUE_NOT_NUMERIC", None
    evidence = Evidence(
        evidence_id=f"ev_{uuid4().hex}",
        evidence_hash=sha256_bytes(raw_value.encode("utf-8")),
        source_file_id=source.source_file_id,
        page=page_number,
        locator=f"design parameter after '{anchor}'",
        raw_value=raw_value,
        normalized_value=float(value),
        unit=str(spec.get("unit") or ""),
        extraction_method="TEXT_LAYER_SPEC_PARAMETER",
        extraction_quality=ExtractionQuality.HIGH,
        extraction_quality_reason=(
            "Parameter value verified on the configured page near its anchor."
        ),
        snippet_text=window[:160],
    )
    return evidence, None, value
