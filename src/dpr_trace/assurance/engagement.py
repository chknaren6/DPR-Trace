"""Engagement configuration — methodology parameters as data, not code.

``config/engagement.yaml`` (optional) overrides these defaults. Every
percentage is parsed as ``Decimal`` from its text form, so a threshold
like ``0.5`` never passes through binary floating point on its way into
the integer-paise money path.

The defaults are prototype choices documented in
``docs/ASSURANCE_METHODOLOGY.md`` — they are not any firm's methodology
and an engagement team is expected to set its own.
"""

from __future__ import annotations

import copy
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

DEFAULT_SECTIONS: list[dict[str, Any]] = [
    {
        "code": "A",
        "title": "Source integrity & readability",
        "standard": "ISA 500 / SA 500 — reliability of information",
        "rules": ["R-TXT-01"],
        "procedure": "Hash-pin every source; confirm a machine-readable text layer.",
    },
    {
        "code": "B",
        "title": "Cross-document consistency",
        "standard": "ISA 500 / SA 500 — inspection & comparison",
        "rules": ["R-CH-01", "R-ST-01", "R-PR-01"],
        "procedure": "Tie every structure row between report and schedule; compare chainage and span.",
    },
    {
        "code": "C",
        "title": "Completeness & declared counts",
        "standard": "ISA 500 / SA 500 — completeness assertion",
        "rules": ["R-CNT-01", "R-COV-01", "R-COMP-01"],
        "procedure": "Recount detail rows against declared totals; test sequence continuity.",
    },
    {
        "code": "D",
        "title": "Estimate arithmetic & integrity",
        "standard": "ISA 500 / SA 500 — recalculation",
        "rules": ["R-BOQ-01", "R-BOQ-02"],
        "procedure": "Recalculate 100% of quantity × rate; foot the stated total; scan duplicates.",
    },
    {
        "code": "E",
        "title": "Specification compliance",
        "standard": "ISA 250 / SA 250 analogue — compliance with codified requirements",
        "rules": ["R-CODE-01"],
        "procedure": "Compare cited design parameters against codified clause limits.",
    },
    {
        "code": "F",
        "title": "Materiality & summary of differences",
        "standard": "ISA 320 & ISA 450 / SA 320 & SA 450",
        "rules": [],
        "procedure": "Set materiality from a cited benchmark; accumulate and evaluate differences.",
    },
    {
        "code": "G",
        "title": "Audit sampling (MUS)",
        "standard": "ISA 530 / SA 530",
        "rules": [],
        "procedure": "Select items by monetary unit for vouching; project and bound misstatement.",
    },
    {
        "code": "H",
        "title": "Forensic data analytics",
        "standard": "ISA 240 & ISA 520 / SA 240 & SA 520",
        "rules": [],
        "procedure": "Digit analysis, approval-threshold avoidance, rate-consistency and duplication tests.",
    },
]

DEFAULTS: dict[str, Any] = {
    "engagement": {
        "engagement_id": "ENG-PROTOTYPE",
        "client": None,
        "engagement_type": (
            "Machine-assisted agreed-upon procedures over a Detailed Project "
            "Report (ISRS 4400 analogue)"
        ),
        "reporting_framework": "Factual findings only — no assurance opinion is expressed.",
        "currency": "INR",
        "team": [],
    },
    "materiality": {
        # auto → stated grand total when R-BOQ-02 cites one, else the
        # population book value of verified BOQ item amounts.
        "benchmark": "auto",
        "overall_pct": "1.0",
        "performance_pct": "75",
        "clearly_trivial_pct": "5",
        "rationale": (
            "Prototype default: 1% of the estimated project cost, with "
            "performance materiality at 75% and a clearly-trivial threshold "
            "at 5% of overall materiality. Set per engagement risk."
        ),
    },
    "sampling": {
        "confidence": "0.95",
        # performance_materiality, or an explicit amount in rupees
        "tolerable_misstatement": "performance_materiality",
        "expected_misstatement_pct_of_tm": "0",
        "seed": None,
        "expansion_factors": {
            "0.99": "1.9", "0.95": "1.6", "0.90": "1.5", "0.85": "1.4",
            "0.80": "1.3", "0.75": "1.3", "0.70": "1.2",
        },
    },
    "forensics": {
        "benford_min_first_digit": 50,
        "benford_min_first_two": 300,
        # Delegation-of-financial-power style limits, in rupees.
        "approval_thresholds_inr": [500000, 1000000, 2500000, 10000000],
        "threshold_band_pct": "5",
        "threshold_alpha": "0.05",
        "ssd_rate_deviation_pct": "15",
        "duplication_top_n": 10,
    },
    "sections": DEFAULT_SECTIONS,
}


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def load_engagement_config(path: str | Path | None) -> dict[str, Any]:
    """Defaults merged with an optional engagement YAML file."""
    override: dict[str, Any] = {}
    if path is not None and Path(path).is_file():
        loaded = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        if not isinstance(loaded, dict):
            raise ValueError(f"Engagement configuration must be a mapping: {path}")
        override = loaded
    config = _merge(DEFAULTS, override)
    config["source"] = str(path) if override else "built-in prototype defaults"
    return config


def dec(value: Any) -> Decimal:
    """Decimal from configuration text; floats are read via their str form."""
    return Decimal(str(value))


def section_for_rule(config: dict[str, Any], rule_id: str) -> dict[str, Any] | None:
    for section in config.get("sections", []):
        if rule_id in section.get("rules", []):
            return section
    return None
