"""Assertion coverage, risk-rated issue register and impact heatmap.

Big-4 style evidence is organised by *assertion*: which procedures give
evidence that the project record is complete, accurate, existent, validly
valued and compliant? This module maps every rule to the assertions it
tests and the ISA 500 procedure type it performs, then reorganises the
run's findings into an internal-audit style issue register:

- impact (1–4)        from severity, or — for monetary findings — from the
                      difference measured against materiality;
- pervasiveness (1–4) from the size of the systemic pattern the finding
                      belongs to (deviation intelligence grouping);
- rating              High / Medium / Low from a published matrix.

Nothing here changes a result; it is a lens over the ledger.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from dpr_trace.assurance.engagement import section_for_rule

ASSERTIONS = (
    ("EXISTENCE", "Existence", "Recorded structures and items exist in every governing document."),
    ("COMPLETENESS", "Completeness", "Everything that should be recorded is recorded — no silent absences."),
    ("ACCURACY", "Accuracy", "Locations, dimensions and counts agree between documents."),
    ("VALUATION", "Valuation", "Amounts are arithmetically correct and supported."),
    ("PRESENTATION", "Presentation & disclosure", "Summary tables and totals present the detail faithfully."),
    ("COMPLIANCE", "Regulatory compliance", "Design parameters meet codified requirements."),
    ("RELIABILITY", "Evidence reliability", "Source information is authentic, versioned and machine-readable."),
)

DEFAULT_RULE_MAP: dict[str, dict[str, Any]] = {
    "R-CH-01": {"assertions": ["ACCURACY"], "procedure": "Inspection & comparison",
                "risk": "A structure is located at different chainages in two governing documents."},
    "R-ST-01": {"assertions": ["ACCURACY"], "procedure": "Inspection & comparison",
                "risk": "Span arrangement differs between documents for the same structure."},
    "R-PR-01": {"assertions": ["EXISTENCE", "COMPLETENESS"], "procedure": "Inspection & tracing",
                "risk": "A record exists in one document and is absent from its counterpart."},
    "R-CNT-01": {"assertions": ["COMPLETENESS", "PRESENTATION"], "procedure": "Recount",
                 "risk": "Declared totals misstate the number of detailed records."},
    "R-COV-01": {"assertions": ["COMPLETENESS"], "procedure": "Sequence & gap testing",
                 "risk": "Rows are missing, duplicated or out of sequence within a table."},
    "R-BOQ-01": {"assertions": ["VALUATION", "ACCURACY"], "procedure": "Recalculation (100%)",
                 "risk": "Item amount differs from quantity × rate."},
    "R-BOQ-02": {"assertions": ["VALUATION", "PRESENTATION", "EXISTENCE"], "procedure": "Footing & duplicate scan",
                 "risk": "Stated total misstates the item sum, or items are duplicated."},
    "R-CODE-01": {"assertions": ["COMPLIANCE"], "procedure": "Inspection against codified limits",
                  "risk": "A design parameter breaches a codified limit."},
    "R-TXT-01": {"assertions": ["RELIABILITY"], "procedure": "Reliability assessment",
                 "risk": "Pages without a text layer cannot be machine-verified."},
    "R-COMP-01": {"assertions": ["COMPLETENESS"], "procedure": "Checklist inspection",
                  "risk": "Required appraisal checklist evidence is absent."},
}

SEVERITY_IMPACT = {
    "Critical": 4, "Major": 3, "PENDING_OFFICER_ASSESSMENT": 2, "Minor": 2, "Advisory": 1,
}
IMPACT_LABELS = {1: "Low", 2: "Moderate", 3: "Significant", 4: "Severe"}
PERVASIVENESS_LABELS = {1: "Isolated", 2: "Recurring", 3: "Systemic", 4: "Pervasive"}
DISPOSED = {"CONFIRMED", "DISMISSED", "ESCALATED"}


def rating(impact: int, pervasiveness: int) -> str:
    """Published matrix — High: severe, or significant and recurring."""
    if impact >= 4 or (impact >= 3 and pervasiveness >= 2):
        return "High"
    if impact >= 3 or (impact >= 2 and pervasiveness >= 3):
        return "Medium"
    return "Low"


def _pervasiveness(group_size: int) -> int:
    if group_size >= 5:
        return 4
    if group_size >= 3:
        return 3
    return 2 if group_size == 2 else 1


def _rule_map(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    merged = {key: dict(value) for key, value in DEFAULT_RULE_MAP.items()}
    for rule, override in (config.get("assertion_map") or {}).items():
        merged.setdefault(rule, {}).update(override or {})
    return merged


def assertion_matrix(package: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    rule_map = _rule_map(config)
    outcomes: dict[str, Counter] = defaultdict(Counter)
    for result in package.get("check_results", []):
        outcomes[result["check_id"]][result["outcome"]] += 1
    rows = []
    for code, label, description in ASSERTIONS:
        rules = [rule for rule, spec in rule_map.items() if code in spec.get("assertions", [])]
        ran = [rule for rule in rules if outcomes.get(rule)]
        totals = Counter()
        for rule in ran:
            totals.update(outcomes[rule])
        real = totals["PASS"] + totals["FINDING"]
        if not ran or real == 0:
            status = "NOT_COVERED"
        elif totals["FINDING"]:
            status = "EXCEPTIONS"
        elif totals["NOT_ASSESSED"]:
            status = "PARTIAL"
        else:
            status = "COVERED"
        rows.append({
            "code": code,
            "assertion": label,
            "description": description,
            "rules": rules,
            "rules_run": ran,
            "procedures": sorted({rule_map[rule]["procedure"] for rule in ran}),
            "pass": totals["PASS"],
            "finding": totals["FINDING"],
            "not_assessed": totals["NOT_ASSESSED"],
            "status": status,
        })
    return {
        "rows": rows,
        "rule_map": rule_map,
        "covered": sum(1 for row in rows if row["status"] in ("COVERED", "EXCEPTIONS", "PARTIAL")),
        "total": len(rows),
    }


def issue_register(
    package: dict[str, Any],
    config: dict[str, Any],
    deviation: dict[str, Any],
    materiality: dict[str, Any],
    sad: dict[str, Any],
    responses: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    responses = responses or {}
    rule_map = _rule_map(config)
    result_by_id = {r["result_id"]: r for r in package.get("check_results", [])}
    group_by_finding = {}
    for group in deviation.get("groups", []):
        for finding_id in group["finding_ids"]:
            group_by_finding[finding_id] = group
    money_by_finding: dict[str, int] = defaultdict(int)
    for row in sad.get("rows", []):
        if row.get("finding_id"):
            money_by_finding[row["finding_id"]] += abs(int(row["amount_paise"]))
    computed = materiality.get("status") == "COMPUTED"

    issues = []
    for finding in package.get("findings", []):
        result = result_by_id.get(finding["result_id"], {})
        rule = result.get("check_id", finding.get("rule_id", "?"))
        group = group_by_finding.get(finding["finding_id"])
        size = group["count"] if group else 1
        impact = SEVERITY_IMPACT.get(finding["severity"], 2)
        impact_basis = f"severity {finding['severity']}"
        amount = money_by_finding.get(finding["finding_id"])
        if amount is not None and computed:
            if amount >= materiality["overall_paise"]:
                impact = 4
            elif amount >= materiality["performance_paise"]:
                impact = 3
            elif amount >= materiality["clearly_trivial_paise"]:
                impact = 2
            else:
                impact = 1
            impact_basis = "difference measured against materiality"
        pervasive = _pervasiveness(size)
        spec = rule_map.get(rule, {})
        section = section_for_rule(config, rule)
        response = responses.get(finding["finding_id"])
        issues.append({
            "finding_id": finding["finding_id"],
            "rule_id": rule,
            "wp_ref": f"WP-{section['code']}" if section else "WP-?",
            "title": result.get("summary", finding.get("impact_type")),
            "assertions": spec.get("assertions", []),
            "risk": spec.get("risk"),
            "severity": finding["severity"],
            "impact": impact,
            "impact_label": IMPACT_LABELS[impact],
            "impact_basis": impact_basis,
            "pervasiveness": pervasive,
            "pervasiveness_label": PERVASIVENESS_LABELS[pervasive],
            "pattern": group["label"] if group else None,
            "pattern_size": size,
            "rating": rating(impact, pervasive),
            "recommendation": (group or {}).get("fix_text") or finding.get("suggested_action"),
            "review_status": finding.get("review_status"),
            "disposed": finding.get("review_status") in DISPOSED,
            "amount_paise": amount,
            "management_response": response,
        })
    order = {"High": 0, "Medium": 1, "Low": 2}
    issues.sort(key=lambda item: (order[item["rating"]], -item["impact"], -item["pervasiveness"], item["rule_id"]))
    for index, issue in enumerate(issues, start=1):
        issue["ref"] = f"OBS-{index:02d}"

    grid = [[{"count": 0, "refs": []} for _ in range(4)] for _ in range(4)]
    for issue in issues:
        cell = grid[issue["impact"] - 1][issue["pervasiveness"] - 1]
        cell["count"] += 1
        cell["refs"].append(issue["ref"])
    heatmap = {
        "impact_labels": [IMPACT_LABELS[i] for i in range(1, 5)],
        "pervasiveness_labels": [PERVASIVENESS_LABELS[i] for i in range(1, 5)],
        "cells": [
            {"impact": i + 1, "pervasiveness": p + 1, "rating": rating(i + 1, p + 1), **grid[i][p]}
            for i in range(4) for p in range(4)
        ],
    }
    ratings = Counter(issue["rating"] for issue in issues)
    return {
        "issues": issues,
        "heatmap": heatmap,
        "ratings": {key: ratings.get(key, 0) for key in ("High", "Medium", "Low")},
        "responses_recorded": sum(1 for issue in issues if issue["management_response"]),
        "matrix_rule": (
            "High = severe impact, or significant impact recurring in ≥2 findings; "
            "Medium = significant impact, or moderate impact that is systemic; else Low."
        ),
    }
