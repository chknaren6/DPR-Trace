"""Materiality and the summary of audit differences (ISA 320 / ISA 450).

Materiality is computed from a *cited* monetary benchmark — the stated
grand total that R-BOQ-02 read from the workbook, or the book value of the
verified item population — never from a typed number. Differences are
accumulated from evidence-linked results only:

- factual (arithmetic)   R-BOQ-01 recalculation findings, 100% of items;
- factual (summation)    R-BOQ-02 stated total vs the sum of item amounts;
- judgmental             duplicate item signatures — intent unconfirmed;
- factual (vouching)     differences the team recorded while vouching the
                         monetary-unit sample;
- projected              the extrapolation of those vouching differences.

The output is an *indicator*: which band the accumulated differences sit
in relative to the thresholds. Whether the estimate is materially
misstated is the engagement partner's judgement, not this module's.
"""

from __future__ import annotations

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from dpr_trace.assurance.engagement import dec
from dpr_trace.assurance.population import boq_population
from dpr_trace.money import format_inr

MONETARY_RULES = {"R-BOQ-01", "R-BOQ-02"}


def pct_of(paise: int, pct: Decimal) -> int:
    """``pct`` percent of an integer-paise amount, half-up to whole paise."""
    return int((Decimal(int(paise)) * pct / Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def compute_materiality(package: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    population = boq_population(package)
    settings = config["materiality"]
    mode = str(settings.get("benchmark", "auto")).strip().casefold()
    stated = population["stated_total"]
    benchmark: dict[str, Any] | None = None

    if mode in ("auto", "stated_total") and stated and stated["stated_paise"] > 0:
        benchmark = {
            "basis": "STATED_TOTAL",
            "label": (
                f"Stated grand total {stated['worksheet']}!{stated['cell']} "
                "(cited by R-BOQ-02)"
            ),
            "paise": stated["stated_paise"],
            "evidence_ids": stated["evidence_ids"],
            "result_id": stated["result_id"],
        }
    elif mode in ("auto", "stated_total", "population") and population["book_value_paise"] > 0:
        benchmark = {
            "basis": "POPULATION_BOOK_VALUE",
            "label": (
                f"Sum of {population['item_count']} verified item amounts on "
                f"{population['worksheet']} (R-BOQ-01)"
            ),
            "paise": population["book_value_paise"],
            "evidence_ids": [],
            "result_id": None,
        }
    else:
        try:
            explicit = dec(settings.get("benchmark"))
        except Exception:  # noqa: BLE001 — any non-numeric setting abstains
            explicit = None
        if explicit is not None and explicit > 0:
            benchmark = {
                "basis": "CONFIGURED_AMOUNT",
                "label": "Benchmark amount set in engagement configuration (not cited)",
                "paise": int((explicit * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)),
                "evidence_ids": [],
                "result_id": None,
            }

    if benchmark is None:
        return {
            "status": "NOT_ASSESSABLE",
            "reason": (
                "No verified monetary benchmark in this run — materiality needs "
                "the cost-estimate workbook (R-BOQ-01/R-BOQ-02) or a configured amount."
            ),
            "population_items": population["item_count"],
        }

    overall_pct = dec(settings["overall_pct"])
    performance_pct = dec(settings["performance_pct"])
    trivial_pct = dec(settings["clearly_trivial_pct"])
    overall = pct_of(benchmark["paise"], overall_pct)
    performance = pct_of(overall, performance_pct)
    trivial = pct_of(overall, trivial_pct)
    return {
        "status": "COMPUTED",
        "benchmark": {**benchmark, "inr": format_inr(benchmark["paise"])},
        "overall_pct": str(overall_pct),
        "performance_pct": str(performance_pct),
        "clearly_trivial_pct": str(trivial_pct),
        "overall_paise": overall,
        "performance_paise": performance,
        "clearly_trivial_paise": trivial,
        "overall_inr": format_inr(overall),
        "performance_inr": format_inr(performance),
        "clearly_trivial_inr": format_inr(trivial),
        "rationale": settings.get("rationale"),
        "config_source": config.get("source"),
    }


def _row(
    kind: str,
    source: str,
    description: str,
    location: str,
    amount_paise: int,
    finding_id: str | None,
    evidence_ids: list[str],
) -> dict[str, Any]:
    return {
        "type": kind,
        "source": source,
        "description": description,
        "location": location,
        "amount_paise": int(amount_paise),
        "amount_inr": format_inr(int(amount_paise)),
        "direction": "Overstatement" if amount_paise > 0 else "Understatement",
        "finding_id": finding_id,
        "evidence_ids": evidence_ids,
    }


def summary_of_differences(
    package: dict[str, Any],
    config: dict[str, Any],
    materiality: dict[str, Any],
    sampling: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Accumulate evidence-linked differences and place them against thresholds."""
    population = boq_population(package)
    items_by_row = {item["row_number"]: item for item in population["items"]}
    rows: list[dict[str, Any]] = []

    for item in population["items"]:
        amount = item["arithmetic_misstatement_paise"]
        if amount:
            rows.append(_row(
                "Factual",
                "Arithmetic recalculation (R-BOQ-01, 100% of items)",
                f"Row {item['row_number']}: {item['description'][:90]}",
                f"{item['worksheet']}!{item['amount_cell']}",
                amount,
                item["finding_id"],
                item["evidence_ids"],
            ))

    stated = population["stated_total"]
    if stated and stated["outcome"] == "FINDING" and stated["delta_paise"]:
        rows.append(_row(
            "Factual",
            "Footing of stated total (R-BOQ-02)",
            "Stated grand total does not equal the sum of item amounts",
            f"{stated['worksheet']}!{stated['cell']}",
            stated["delta_paise"],
            stated["finding_id"],
            stated["evidence_ids"],
        ))

    for group in population["duplicate_groups"]:
        repeated = [
            items_by_row[number]
            for number in group.get("row_numbers", [])[1:]
            if number in items_by_row
        ]
        amount = sum(item["book_paise"] for item in repeated)
        if amount:
            rows.append(_row(
                "Judgmental",
                "Duplicate item signature (R-BOQ-02) — intent unconfirmed",
                f"Rows {', '.join(str(n) for n in group.get('row_numbers', []))}: "
                f"{str(group.get('description', ''))[:80]}",
                ", ".join(f"{item['worksheet']}!{item['amount_cell']}" for item in repeated),
                amount,
                group.get("finding_id"),
                [eid for item in repeated for eid in item["evidence_ids"]],
            ))

    evaluation = (sampling or {}).get("evaluation") or {}
    for vouched in evaluation.get("vouched_differences", []):
        rows.append(_row(
            "Factual",
            "Vouching of sampled item (ISA 530 sample)",
            f"Row {vouched['row_number']}: {vouched['description'][:90]}",
            f"{vouched['worksheet']}!{vouched['amount_cell']}",
            vouched["valuation_misstatement_paise"],
            vouched.get("finding_id"),
            vouched.get("evidence_ids", []),
        ))
    projected_extra = int(evaluation.get("projected_beyond_identified_paise") or 0)
    if projected_extra:
        rows.append(_row(
            "Projected",
            "Extrapolation of sample vouching differences (MUS)",
            "Best estimate of further misstatement in the unsampled population",
            "Population",
            projected_extra,
            None,
            [],
        ))

    computed = materiality.get("status") == "COMPUTED"
    trivial = materiality.get("clearly_trivial_paise", 0) if computed else 0
    for index, row in enumerate(rows, start=1):
        row["ref"] = f"SAD-{index:02d}"
        row["clearly_trivial"] = computed and abs(row["amount_paise"]) < trivial
        row["accumulated"] = not row["clearly_trivial"]

    accumulated = [row for row in rows if row["accumulated"]]
    over = sum(row["amount_paise"] for row in accumulated if row["amount_paise"] > 0)
    under = sum(-row["amount_paise"] for row in accumulated if row["amount_paise"] < 0)
    gross = over + under
    by_type = Counter()
    for row in accumulated:
        by_type[row["type"]] += abs(row["amount_paise"])

    indicator = "NOT_ASSESSABLE"
    narrative = "Materiality could not be computed, so differences are listed without evaluation."
    if computed:
        if gross >= materiality["overall_paise"]:
            indicator = "ABOVE_OVERALL_MATERIALITY"
            narrative = (
                f"Accumulated differences of {format_inr(gross)} (gross) exceed overall "
                f"materiality of {materiality['overall_inr']}. The estimate may be "
                "materially misstated — partner evaluation required."
            )
        elif gross >= materiality["performance_paise"]:
            indicator = "ABOVE_PERFORMANCE_MATERIALITY"
            narrative = (
                f"Accumulated differences of {format_inr(gross)} exceed performance "
                f"materiality of {materiality['performance_inr']} but remain below overall "
                "materiality — consider whether further procedures are needed."
            )
        else:
            indicator = "BELOW_PERFORMANCE_MATERIALITY"
            narrative = (
                f"Accumulated differences of {format_inr(gross)} are below performance "
                f"materiality of {materiality['performance_inr']}."
            )

    result_by_id = {r["result_id"]: r for r in package.get("check_results", [])}
    qualitative = Counter()
    qualitative_rules = Counter()
    for finding in package.get("findings", []):
        rule = result_by_id.get(finding["result_id"], {}).get("check_id", "?")
        if rule in MONETARY_RULES:
            continue
        qualitative[finding["severity"]] += 1
        qualitative_rules[rule] += 1

    headroom = (
        materiality["performance_paise"] - gross if computed else None
    )
    return {
        "rows": rows,
        "accumulated_count": len(accumulated),
        "clearly_trivial_count": len(rows) - len(accumulated),
        "overstatement_paise": over,
        "understatement_paise": under,
        "gross_paise": gross,
        "net_paise": over - under,
        "overstatement_inr": format_inr(over),
        "understatement_inr": format_inr(under),
        "gross_inr": format_inr(gross),
        "net_inr": format_inr(over - under),
        "by_type_paise": dict(by_type),
        "headroom_to_pm_paise": headroom,
        "headroom_to_pm_inr": format_inr(headroom) if headroom is not None else None,
        "utilisation_of_pm_pct": (
            str((Decimal(gross) * 100 / Decimal(materiality["performance_paise"])).quantize(Decimal("0.1")))
            if computed and materiality["performance_paise"]
            else None
        ),
        "indicator": indicator,
        "narrative": narrative,
        "comparison_basis": (
            "Gross (absolute) accumulation of differences at or above the clearly-"
            "trivial threshold — conservative prototype policy."
        ),
        "qualitative": {
            "count": sum(qualitative.values()),
            "by_severity": dict(qualitative),
            "by_rule": dict(qualitative_rules),
            "note": (
                "Non-monetary findings (record completeness, declared counts, "
                "chainage, specification) can be material by nature regardless "
                "of amount (ISA 450 / SA 450 qualitative considerations)."
            ),
        },
        "partner_judgement_required": True,
    }
