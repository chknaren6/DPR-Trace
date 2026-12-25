"""Monetary-unit sampling (ISA 530 / SA 530) over the BOQ population.

The engine already recalculates 100% of item arithmetic (R-BOQ-01), so the
arithmetic differences are *factual*, not sampled. What remains for the
engagement team is valuation: are the quantities and rates themselves
supported by measurement books, drawings and the schedule of rates? That
is manual vouching — this module plans and selects the sample for it,
then projects and bounds whatever differences the team records.

Method (classical MUS / probability-proportional-to-size):

- reliability factors are the Poisson upper limits computed from the
  distribution itself (not a table lookup) — they agree with published
  AICPA tables to two decimals (95%: 3.00, 4.75, 6.30, 7.76, ...);
- n = ceil(BV × RF₀ / (TM − EM × EF)); sampling interval J = floor(BV / n);
- systematic selection on cumulative paise from a random start derived
  from SHA-256 of the run id and parameters — the same run and parameters
  always reproduce the same sample (re-performable by a reviewer);
- items at or above J form the top stratum (examined 100%, never projected);
- UML = basic precision + Σ projected taintings × incremental factors +
  top-stratum differences, computed separately for over- and understatement.
"""

from __future__ import annotations

import math
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from functools import lru_cache
from hashlib import sha256
from typing import Any

from dpr_trace.assurance.engagement import dec
from dpr_trace.assurance.population import boq_population
from dpr_trace.money import format_inr

FACTOR_PLACES = Decimal("0.0001")


def _poisson_cdf(k: int, lam: float) -> float:
    term = math.exp(-lam)
    total = term
    for j in range(1, k + 1):
        term *= lam / j
        total += term
    return total


@lru_cache(maxsize=512)
def poisson_upper_limit(errors: int, confidence: str) -> Decimal:
    """λ such that P(X ≤ errors | λ) = 1 − confidence, to 4 decimals."""
    target = 1.0 - float(confidence)
    low, high = 0.0, 50.0 + 5.0 * errors
    for _ in range(200):
        middle = (low + high) / 2
        if _poisson_cdf(errors, middle) > target:
            low = middle
        else:
            high = middle
    return Decimal(f"{high:.6f}").quantize(FACTOR_PLACES, rounding=ROUND_HALF_UP)


def _paise(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _tolerable(config: dict[str, Any], materiality: dict[str, Any], override_inr: Any) -> int | None:
    if override_inr not in (None, ""):
        return _paise(dec(override_inr) * 100)
    setting = config["sampling"].get("tolerable_misstatement", "performance_materiality")
    if str(setting).strip().casefold() == "performance_materiality":
        if materiality.get("status") != "COMPUTED":
            return None
        return int(materiality["performance_paise"])
    return _paise(dec(setting) * 100)


def plan_sample(
    package: dict[str, Any],
    config: dict[str, Any],
    materiality: dict[str, Any],
    *,
    confidence: Any = None,
    tolerable_inr: Any = None,
    expected_pct: Any = None,
    seed: Any = None,
) -> dict[str, Any]:
    population = boq_population(package)
    settings = config["sampling"]
    confidence_text = str(confidence if confidence not in (None, "") else settings["confidence"])
    conf = dec(confidence_text)
    if not Decimal("0.5") <= conf < Decimal(1):
        raise ValueError("Confidence must be between 0.50 and 0.99")
    items = [item for item in population["items"] if item["book_paise"] > 0]
    non_positive = [item for item in population["items"] if item["book_paise"] <= 0]
    book_value = sum(item["book_paise"] for item in items)
    base = {
        "population_items": len(items),
        "excluded_non_positive": [
            {"row_number": i["row_number"], "description": i["description"], "book_paise": i["book_paise"]}
            for i in non_positive
        ],
        "excluded_unverified": population["excluded"],
        "book_value_paise": book_value,
        "book_value_inr": format_inr(book_value),
        "confidence": str(conf),
    }
    if not items:
        return {**base, "status": "NOT_ASSESSABLE",
                "reason": "No verified positive item amounts — nothing to sample."}

    tolerable = _tolerable(config, materiality, tolerable_inr)
    if tolerable is None or tolerable <= 0:
        return {**base, "status": "NOT_ASSESSABLE",
                "reason": "Tolerable misstatement unavailable — set materiality or an explicit amount."}
    em_pct = dec(expected_pct if expected_pct not in (None, "") else settings.get("expected_misstatement_pct_of_tm", "0"))
    expected = _paise(Decimal(tolerable) * em_pct / 100)
    factors = {dec(key): dec(value) for key, value in settings.get("expansion_factors", {}).items()}
    expansion = factors.get(conf)
    if expansion is None:
        nearest = min(factors, key=lambda key: abs(key - conf)) if factors else None
        expansion = factors.get(nearest, Decimal("1.6")) if nearest is not None else Decimal("1.6")
    reliability = poisson_upper_limit(0, str(conf))
    denominator = Decimal(tolerable) - Decimal(expected) * expansion
    if denominator <= 0:
        return {**base, "status": "NOT_ASSESSABLE",
                "reason": "Expected misstatement × expansion factor meets or exceeds tolerable misstatement — "
                          "sampling cannot support a conclusion; consider 100% examination."}

    planned = int((Decimal(book_value) * reliability / denominator).to_integral_value(rounding=ROUND_CEILING))
    planned = max(planned, 1)
    seed_material = "|".join((
        "dpr-trace-mus-v1",
        str(package["run"]["run_id"]),
        str(conf), str(tolerable), str(expected), str(seed or ""),
    ))
    seed_hash = sha256(seed_material.encode("utf-8")).hexdigest()

    required = planned
    if planned >= len(items):
        planned = len(items)
        interval = None
        start = None
        selected = [dict(item, hits=1, top_stratum=True, selection_point=None) for item in items]
        method = "100% examination — planned sample size reaches the population"
    else:
        interval = book_value // planned
        start = int(seed_hash, 16) % interval + 1
        selected = []
        cumulative = 0
        point = start
        for item in items:
            high = cumulative + item["book_paise"]
            cumulative = high
            if point > high:
                continue
            hits = (high - point) // interval + 1
            selected.append(dict(
                item,
                hits=hits,
                top_stratum=item["book_paise"] >= interval,
                selection_point=point,
                cumulative_paise=high,
            ))
            point += hits * interval
        method = "Systematic monetary-unit selection with a seeded random start"

    for index, item in enumerate(selected, start=1):
        item["sample_ref"] = f"S-{index:03d}"
    return {
        **base,
        "status": "PLANNED",
        "method": method,
        "tolerable_paise": tolerable,
        "tolerable_inr": format_inr(tolerable),
        "expected_paise": expected,
        "expected_inr": format_inr(expected),
        "expected_pct_of_tm": str(em_pct),
        "reliability_factor": str(reliability),
        "expansion_factor": str(expansion),
        "planned_sample_size": planned,
        "required_sample_size": required,
        "selected_items": len(selected),
        "top_stratum_items": sum(1 for item in selected if item["top_stratum"]),
        "interval_paise": interval,
        "interval_inr": format_inr(interval) if interval else None,
        "random_start_paise": start,
        "seed_hash": seed_hash,
        "seed_material": seed_material,
        "coverage_paise": sum(item["book_paise"] for item in selected),
        "coverage_pct": str((Decimal(sum(item["book_paise"] for item in selected)) * 100 / Decimal(book_value)).quantize(Decimal("0.1"))),
        "sample": selected,
    }


def _bound(taintings: list[Decimal], interval: int, conf: str, top: int) -> dict[str, Any]:
    ordered = sorted(taintings, reverse=True)
    basic = poisson_upper_limit(0, conf) * interval
    projected = sum((t * interval for t in ordered), Decimal(0))
    upper = basic
    allowance = Decimal(0)
    for rank, tainting in enumerate(ordered, start=1):
        increment = poisson_upper_limit(rank, conf) - poisson_upper_limit(rank - 1, conf)
        upper += tainting * interval * increment
        allowance += tainting * interval * (increment - 1)
    return {
        "basic_precision_paise": _paise(basic),
        "projected_paise": _paise(projected) + top,
        "incremental_allowance_paise": _paise(allowance),
        "upper_limit_paise": _paise(upper) + top,
        "top_stratum_paise": top,
        "errors": len(ordered),
    }


def evaluate_sample(plan: dict[str, Any], vouching: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Project and bound the valuation differences the team recorded."""
    if plan.get("status") != "PLANNED":
        return {"status": "NOT_ASSESSABLE", "reason": plan.get("reason")}
    conf = plan["confidence"]
    interval = plan["interval_paise"]
    rows: list[dict[str, Any]] = []
    over_t: list[Decimal] = []
    under_t: list[Decimal] = []
    top_over = top_under = 0
    identified_lower_over = identified_lower_under = 0
    vouched_differences: list[dict[str, Any]] = []
    pending = 0
    for item in plan["sample"]:
        record = vouching.get(item["result_id"])
        row = {
            "sample_ref": item["sample_ref"],
            "result_id": item["result_id"],
            "row_number": item["row_number"],
            "description": item["description"],
            "book_paise": item["book_paise"],
            "arithmetic_paise": item["arithmetic_paise"],
            "top_stratum": item["top_stratum"],
            "vouched_paise": None,
            "valuation_misstatement_paise": None,
            "tainting": None,
            "status": "PENDING_VOUCHING",
        }
        if record is None:
            pending += 1
            rows.append(row)
            continue
        vouched = int(record["vouched_paise"])
        difference = item["arithmetic_paise"] - vouched
        tainting = Decimal(difference) / Decimal(item["book_paise"])
        row.update({
            "vouched_paise": vouched,
            "valuation_misstatement_paise": difference,
            "tainting": str(tainting.quantize(Decimal("0.0001"))),
            "status": "VOUCHED_EXCEPTION" if difference else "VOUCHED_NO_EXCEPTION",
            "note": record.get("note"),
            "actor": record.get("actor"),
        })
        rows.append(row)
        if not difference:
            continue
        vouched_differences.append({
            **{k: item[k] for k in ("row_number", "description", "worksheet", "amount_cell", "finding_id", "evidence_ids")},
            "valuation_misstatement_paise": difference,
        })
        if item["top_stratum"] or interval is None:
            if difference > 0:
                top_over += difference
            else:
                top_under += -difference
        elif difference > 0:
            over_t.append(tainting)
            identified_lower_over += difference
        else:
            under_t.append(-tainting)
            identified_lower_under += -difference

    if interval is None:
        over = {"basic_precision_paise": 0, "projected_paise": top_over, "incremental_allowance_paise": 0,
                "upper_limit_paise": top_over, "top_stratum_paise": top_over, "errors": 0}
        under = {"basic_precision_paise": 0, "projected_paise": top_under, "incremental_allowance_paise": 0,
                 "upper_limit_paise": top_under, "top_stratum_paise": top_under, "errors": 0}
    else:
        over = _bound(over_t, interval, conf, top_over)
        under = _bound(under_t, interval, conf, top_under)

    tolerable = plan["tolerable_paise"]
    if pending == len(plan["sample"]):
        conclusion = "NOT_STARTED"
        narrative = (
            f"No sampled item has been vouched yet. If all {len(plan['sample'])} items vouch "
            f"without exception, the upper misstatement limit equals basic precision of "
            f"{format_inr(over['basic_precision_paise'])} against tolerable misstatement of "
            f"{format_inr(tolerable)}."
        )
    else:
        supports = over["upper_limit_paise"] <= tolerable and under["upper_limit_paise"] <= tolerable
        conclusion = ("SUPPORTS" if supports else "DOES_NOT_SUPPORT") + ("_PROVISIONAL" if pending else "")
        narrative = (
            f"Upper misstatement limit {format_inr(over['upper_limit_paise'])} (overstatement) and "
            f"{format_inr(under['upper_limit_paise'])} (understatement) at {Decimal(conf) * 100:.0f}% "
            f"confidence against tolerable misstatement of {format_inr(tolerable)}: the sample "
            + ("supports" if supports else "does not support")
            + " the conclusion that the population is not misstated by more than tolerable misstatement"
            + (f" — provisional, {pending} item(s) still to vouch." if pending else ".")
        )
    projected_net_beyond = (
        (over["projected_paise"] - over["top_stratum_paise"] - identified_lower_over)
        - (under["projected_paise"] - under["top_stratum_paise"] - identified_lower_under)
    )
    for key in ("basic_precision_paise", "projected_paise", "incremental_allowance_paise", "upper_limit_paise"):
        over[key.replace("_paise", "_inr")] = format_inr(over[key])
        under[key.replace("_paise", "_inr")] = format_inr(under[key])
    return {
        "status": "EVALUATED" if pending < len(plan["sample"]) else "PENDING",
        "rows": rows,
        "vouched": len(plan["sample"]) - pending,
        "pending": pending,
        "exceptions": len(vouched_differences),
        "overstatement": over,
        "understatement": under,
        "tolerable_paise": tolerable,
        "conclusion": conclusion,
        "narrative": narrative,
        "vouched_differences": vouched_differences,
        "projected_beyond_identified_paise": projected_net_beyond,
        "note": (
            "Arithmetic differences are excluded from projection — R-BOQ-01 recalculated "
            "100% of items, so they are factual. The sample bounds valuation differences "
            "(quantity and rate support) recorded during vouching."
        ),
    }
