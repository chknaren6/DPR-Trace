"""Typed records shared by extraction, checking, review and export layers."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class CheckOutcome(StrEnum):
    PASS = "PASS"
    FINDING = "FINDING"
    NOT_ASSESSED = "NOT_ASSESSED"


class MatchStatus(StrEnum):
    CONFIRMED_MATCH = "CONFIRMED_MATCH"
    CANDIDATE_MATCH = "CANDIDATE_MATCH"
    UNMATCHED = "UNMATCHED"


class ExtractionQuality(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ReviewStatus(StrEnum):
    OPEN = "OPEN"
    NEEDS_OFFICER_RESOLUTION = "NEEDS_OFFICER_RESOLUTION"
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"
    ESCALATED = "ESCALATED"


@dataclass(frozen=True)
class SourceFile:
    source_file_id: str
    file_name: str
    file_hash: str
    page_count: int
    file_type: str


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    evidence_hash: str
    source_file_id: str
    page: int
    locator: str
    raw_value: str
    normalized_value: str | int | float | None
    unit: str | None
    extraction_method: str
    extraction_quality: ExtractionQuality
    extraction_quality_reason: str
    bbox: tuple[float, float, float, float] | None = None
    crop_reference: str | None = None
    snippet_text: str | None = None
    table_id: str | None = None
    row_id: str | None = None
    row_bbox: tuple[float, float, float, float] | None = None
    worksheet_name: str | None = None
    cell_ref: str | None = None
    formula_text: str | None = None


@dataclass(frozen=True)
class CheckRun:
    run_id: str
    timestamp: str
    app_version: str
    rule_pack_version: str
    project_reference: str | None
    source_file_ids: tuple[str, ...]
    severity_policy_version: str = "severity-policy-v1.0"
    profile: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckRunResult:
    result_id: str
    run_id: str
    check_id: str
    rule_id: str
    rule_version: str
    outcome: CheckOutcome
    evidence_ids: tuple[str, ...]
    summary: str
    details: dict[str, Any]
    match_status: MatchStatus | None = None
    not_assessed_reason: str | None = None
    verdict_status: str | None = None
    verdict_abstention_reason: str | None = None


@dataclass(frozen=True)
class Finding:
    finding_id: str
    result_id: str
    impact_type: str
    severity: str
    suggested_action: str
    review_status: ReviewStatus
    match_basis: dict[str, Any]


@dataclass(frozen=True)
class ReviewEvent:
    event_id: str
    finding_id: str
    decision: ReviewStatus
    reason: str
    actor_label: str
    timestamp: str
