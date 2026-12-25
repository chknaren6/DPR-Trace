"""Forensic data analytics over the BOQ population (ISA 240 / ISA 520).

These are risk *indicators* that direct targeted procedures — they never
create findings. Each test either reports a statistic with the item
citations behind it, or abstains with the reason (population too small,
no workbook in the run).

Tests:

- Benford first-digit and first-two-digits tests on item amounts ≥ ₹10,
  with Nigrini's mean-absolute-deviation conformity bands, per-digit
  z-statistics (continuity-corrected) and a chi-square p-value;
- approval-threshold avoidance ("cliff") — amounts clustering just under
  a delegation-of-financial-power limit versus just over it, tested with an
  exact one-sided binomial test on log-symmetric bands;
- same-same-different — identical description and unit priced at
  different rates, with each item's deviation from the group median;
- number duplication — the most frequently repeated amounts.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from fractions import Fraction
from typing import Any

from dpr_trace.assurance.engagement import dec
from dpr_trace.assurance.population import boq_population
from dpr_trace.money import format_inr

FIRST_DIGIT_MAD = ((0.006, "Close conformity"), (0.012, "Acceptable conformity"),
                   (0.015, "Marginally acceptable conformity"))
FIRST_TWO_MAD = ((0.0012, "Close conformity"), (0.0018, "Acceptable conformity"),
                 (0.0022, "Marginally acceptable conformity"))
MIN_DIGIT_AMOUNT_PAISE = 1000  # ₹10 — smaller amounts distort the digit tests


def _upper_regularized_gamma(s: float, x: float) -> float:
    if x <= 0:
        return 1.0
    log_prefix = -x + s * math.log(x) - math.lgamma(s)
    if x < s + 1:
        term = 1.0 / s
        total = term
        n = s
        for _ in range(10_000):
            n += 1
            term *= x / n
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        return max(0.0, 1.0 - total * math.exp(log_prefix))
    tiny = 1e-300
    b = x + 1 - s
    c = 1 / tiny
    d = 1 / b
    h = d
    for i in range(1, 10_000):
        an = -i * (i - s)
        b += 2
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-15:
            break
    return math.exp(log_prefix) * h


def chi_square_sf(statistic: float, dof: int) -> float:
    """P(χ² ≥ statistic) for ``dof`` degrees of freedom."""
    return _upper_regularized_gamma(dof / 2.0, statistic / 2.0)


def binomial_upper_tail(successes: int, trials: int, p: Fraction = Fraction(1, 2)) -> float:
    """Exact P(X ≥ successes) for X ~ Binomial(trials, p)."""
    if trials <= 0:
        return 1.0
    total = Fraction(0)
    for k in range(successes, trials + 1):
        total += math.comb(trials, k) * p**k * (1 - p) ** (trials - k)
    return float(total)


def _conformity(mad: float, bands: tuple[tuple[float, str], ...]) -> str:
    for limit, label in bands:
        if mad <= limit:
            return label
    return "Nonconformity"


def _digit_test(values: list[int], width: int, min_n: int) -> dict[str, Any]:
    eligible = [v for v in values if v >= MIN_DIGIT_AMOUNT_PAISE]
    n = len(eligible)
    digits = range(1, 10) if width == 1 else range(10, 100)
    base = {
        "test": "First digit" if width == 1 else "First two digits",
        "n": n,
        "min_n": min_n,
        "excluded_small": len(values) - n,
    }
    if n < min_n:
        return {**base, "status": "INSUFFICIENT_POPULATION",
                "reason": f"{n} amounts ≥ ₹10; at least {min_n} are needed for a meaningful test."}
    counts = Counter(int(str(v)[:width]) for v in eligible)
    rows = []
    chi = 0.0
    abs_dev = 0.0
    for digit in digits:
        expected_p = math.log10(1 + 1 / digit)
        observed = counts.get(digit, 0)
        observed_p = observed / n
        diff = abs(observed_p - expected_p)
        correction = 1 / (2 * n)
        numerator = diff - correction if correction < diff else diff
        z = numerator / math.sqrt(expected_p * (1 - expected_p) / n)
        expected_count = expected_p * n
        chi += (observed - expected_count) ** 2 / expected_count
        abs_dev += diff
        rows.append({
            "digit": digit,
            "observed": observed,
            "observed_pct": round(observed_p * 100, 3),
            "expected_pct": round(expected_p * 100, 3),
            "expected_count": round(expected_count, 2),
            "z": round(z, 3),
            "significant": z > 1.96,
            "direction": "excess" if observed_p > expected_p else "deficit",
        })
    mad = abs_dev / len(rows)
    # MAD expected from sampling noise alone at this N (normal approximation
    # to each digit's binomial proportion). Nigrini's bands were calibrated on
    # large data sets; subtracting the noise floor stops a perfectly
    # conforming population of ~1,000 amounts reading as nonconforming.
    expected_mad = sum(
        math.sqrt(2 * p * (1 - p) / (math.pi * n))
        for p in (math.log10(1 + 1 / d) for d in digits)
    ) / len(rows)
    excess = max(0.0, mad - expected_mad)
    bands = FIRST_DIGIT_MAD if width == 1 else FIRST_TWO_MAD
    dof = len(rows) - 1
    return {
        **base,
        "status": "TESTED",
        "rows": rows,
        "mad": round(mad, 5),
        "expected_mad": round(expected_mad, 5),
        "excess_mad": round(excess, 5),
        "mad_bands": [{"limit": limit, "label": label} for limit, label in bands],
        "conformity": _conformity(excess, bands),
        "raw_conformity": _conformity(mad, bands),
        "conformity_basis": "Size-adjusted: excess MAD (observed − expected at this N) against Nigrini's bands",
        "chance_false_positives": round(0.05 * len(rows), 1),
        "chi_square": round(chi, 3),
        "dof": dof,
        "p_value": round(chi_square_sf(chi, dof), 5),
        "significant_digits": [row["digit"] for row in rows if row["significant"]],
        "spikes": [row["digit"] for row in rows if row["significant"] and row["direction"] == "excess"],
    }


def _threshold_test(items: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    settings = config["forensics"]
    band = dec(settings.get("threshold_band_pct", "5")) / 100
    alpha = float(dec(settings.get("threshold_alpha", "0.05")))
    out = []
    for threshold_inr in settings.get("approval_thresholds_inr", []) or []:
        threshold = int(dec(threshold_inr) * 100)
        lower = int((Decimal(threshold) / (1 + band)).to_integral_value(rounding=ROUND_CEILING))
        upper = int((Decimal(threshold) * (1 + band)).to_integral_value(rounding=ROUND_FLOOR))
        below = [i for i in items if lower <= i["book_paise"] < threshold]
        above = [i for i in items if threshold <= i["book_paise"] < upper]
        trials = len(below) + len(above)
        p_value = binomial_upper_tail(len(below), trials) if trials else 1.0
        flagged = trials >= 5 and len(below) > len(above) and p_value < alpha
        out.append({
            "threshold_paise": threshold,
            "threshold_inr": format_inr(threshold),
            "band_pct": str(band * 100),
            "below_band": f"{format_inr(lower)} – {format_inr(threshold - 1)}",
            "above_band": f"{format_inr(threshold)} – {format_inr(upper - 1)}",
            "just_below": len(below),
            "just_above": len(above),
            "p_value": round(p_value, 5),
            "status": "FLAGGED" if flagged else ("INSUFFICIENT_DATA" if trials < 5 else "NOT_SIGNIFICANT"),
            "items": [
                {"row_number": i["row_number"], "description": i["description"],
                 "cell": f"{i['worksheet']}!{i['amount_cell']}", "book_inr": format_inr(i["book_paise"]),
                 "evidence_id": i["amount_evidence_id"]}
                for i in below
            ],
        })
    return out


def _normalise(text: str) -> str:
    return " ".join(str(text or "").casefold().split())


def _ssd_test(items: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    limit = dec(config["forensics"].get("ssd_rate_deviation_pct", "15"))
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        if item.get("rate") in (None, ""):
            continue
        groups[(_normalise(item["description"]), _normalise(item.get("unit") or ""))].append(item)
    out = []
    for (description, unit), members in groups.items():
        rates = sorted(Decimal(str(m["rate"])) for m in members)
        if len(members) < 2 or len(set(rates)) < 2:
            continue
        middle = len(rates) // 2
        median = rates[middle] if len(rates) % 2 else (rates[middle - 1] + rates[middle]) / 2
        rows = []
        for member in members:
            rate = Decimal(str(member["rate"]))
            deviation = ((rate - median) * 100 / median) if median else Decimal(0)
            rows.append({
                "row_number": member["row_number"],
                "cell": f"{member['worksheet']}!{member['amount_cell']}",
                "rate": str(rate),
                "deviation_pct": str(deviation.quantize(Decimal("0.1"))),
                "outlier": abs(deviation) > limit,
                "evidence_ids": member["evidence_ids"],
            })
        spread = (rates[-1] - rates[0]) * 100 / median if median else Decimal(0)
        out.append({
            "description": members[0]["description"],
            "unit": members[0].get("unit"),
            "items": len(members),
            "distinct_rates": len(set(rates)),
            "median_rate": str(median),
            "spread_pct": str(spread.quantize(Decimal("0.1"))),
            "outliers": sum(1 for row in rows if row["outlier"]),
            "rows": sorted(rows, key=lambda row: row["row_number"]),
        })
    out.sort(key=lambda group: (-group["outliers"], -Decimal(group["spread_pct"])))
    return out


def forensic_analytics(package: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    population = boq_population(package)
    items = [item for item in population["items"] if item["book_paise"] > 0]
    settings = config["forensics"]
    if not items:
        return {
            "status": "NOT_ASSESSABLE",
            "reason": "No verified workbook amounts in this run — forensic tests need the cost estimate.",
            "indicators": [],
        }
    amounts = [item["book_paise"] for item in items]
    first = _digit_test(amounts, 1, int(settings.get("benford_min_first_digit", 50)))
    first_two = _digit_test(amounts, 2, int(settings.get("benford_min_first_two", 300)))
    thresholds = _threshold_test(items, config)
    ssd = _ssd_test(items, config)
    duplication = [
        {"amount_paise": amount, "amount_inr": format_inr(amount), "count": count,
         "rows": [i["row_number"] for i in items if i["book_paise"] == amount]}
        for amount, count in Counter(amounts).most_common(int(settings.get("duplication_top_n", 10)))
        if count > 1
    ]

    indicators = []
    for test in (first, first_two):
        if test["status"] != "TESTED":
            indicators.append({"level": "grey", "test": test["test"], "text": test["reason"]})
            continue
        level = {"Close conformity": "green", "Acceptable conformity": "green",
                 "Marginally acceptable conformity": "amber"}.get(test["conformity"], "red")
        spikes = ", ".join(str(d) for d in test["spikes"][:6])
        indicators.append({
            "level": level,
            "test": f"Benford — {test['test'].lower()}",
            "text": f"{test['conformity']} (excess MAD {test['excess_mad']}, raw {test['mad']}, n={test['n']})"
            + (f"; significant excess at {spikes} (≈{test['chance_false_positives']} expected by chance)"
               if spikes else ""),
        })
    for row in thresholds:
        if row["status"] == "FLAGGED":
            indicators.append({
                "level": "red",
                "test": "Approval-threshold avoidance",
                "text": f"{row['just_below']} amounts just below {row['threshold_inr']} vs "
                        f"{row['just_above']} just above (p={row['p_value']})",
            })
    outlier_groups = [group for group in ssd if group["outliers"]]
    if outlier_groups:
        indicators.append({
            "level": "amber",
            "test": "Same item, different rate",
            "text": f"{len(outlier_groups)} item description(s) priced inconsistently; "
                    f"{sum(g['outliers'] for g in outlier_groups)} rate(s) deviate beyond "
                    f"{settings.get('ssd_rate_deviation_pct')}% of the group median",
        })
    heavy = [row for row in duplication if row["count"] >= 3]
    if heavy:
        indicators.append({
            "level": "amber",
            "test": "Number duplication",
            "text": f"{len(heavy)} amount(s) repeat three or more times — most frequent "
                    f"{heavy[0]['amount_inr']} × {heavy[0]['count']}",
        })
    worst = "green"
    for indicator in indicators:
        if indicator["level"] == "red":
            worst = "red"
            break
        if indicator["level"] == "amber":
            worst = "amber"
    return {
        "status": "TESTED",
        "population_items": len(items),
        "benford_first_digit": first,
        "benford_first_two": first_two,
        "threshold_avoidance": thresholds,
        "same_same_different": ssd,
        "number_duplication": duplication,
        "indicators": indicators,
        "overall_level": worst,
        "disclaimer": (
            "Forensic indicators direct targeted procedures; they are not findings and "
            "do not by themselves suggest error or fraud. Legitimate estimates can deviate "
            "from Benford's distribution (e.g. capped or rate-driven amounts)."
        ),
    }
