"""The monetary population — BOQ items reconstructed from cited results.

Materiality, sampling and forensic analytics all read one population
built here from R-BOQ-01 results (each item carries its quantity, rate
and amount cell evidence) and R-BOQ-02 results (stated total, duplicate
signatures). Nothing is re-read from the workbook; every amount traces to
an evidence record already in the run package.

Integer paise throughout:

- ``book_paise``        stated amount in the workbook (the "book value");
- ``arithmetic_paise``  quantity × rate re-performed at full precision;
- ``arithmetic_misstatement_paise`` book − arithmetic, only when R-BOQ-01
  reported a FINDING (a PASS within displayed precision is zero).
"""

from __future__ import annotations

from typing import Any


def _field_evidence(evidence: list[dict[str, Any]], field: str) -> dict[str, Any] | None:
    marker = f"({field})"
    return next((item for item in evidence if marker in str(item.get("locator", ""))), None)


def boq_population(package: dict[str, Any]) -> dict[str, Any]:
    evidence_by_id = {item["evidence_id"]: item for item in package.get("evidence", [])}
    finding_by_result = {f["result_id"]: f for f in package.get("findings", [])}
    items: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    stated_total: dict[str, Any] | None = None
    duplicate_groups: list[dict[str, Any]] = []
    worksheet = None

    for result in package.get("check_results", []):
        details = result.get("details") or {}
        if result["check_id"] == "R-BOQ-01":
            if details.get("row_number") is None:
                continue
            worksheet = worksheet or details.get("worksheet")
            if result["outcome"] == "NOT_ASSESSED" or "stated_paise" not in details:
                excluded.append({
                    "result_id": result["result_id"],
                    "row_number": details.get("row_number"),
                    "description": details.get("description"),
                    "reason": result.get("not_assessed_reason") or "AMOUNT_NOT_VERIFIED",
                })
                continue
            linked = [
                evidence_by_id[eid]
                for eid in result.get("evidence_ids", [])
                if eid in evidence_by_id
            ]
            amount_ev = _field_evidence(linked, "amount")
            quantity_ev = _field_evidence(linked, "quantity")
            rate_ev = _field_evidence(linked, "rate")
            book = int(details["stated_paise"])
            arithmetic = int(details["calculated_paise"])
            finding = finding_by_result.get(result["result_id"])
            items.append({
                "result_id": result["result_id"],
                "finding_id": finding["finding_id"] if finding else None,
                "row_number": int(details["row_number"]),
                "item": details.get("item_identifier"),
                "description": str(details.get("description") or ""),
                "worksheet": details.get("worksheet"),
                "quantity": details.get("quantity"),
                "rate": details.get("rate"),
                "unit": (quantity_ev or {}).get("unit"),
                "rate_unit": (rate_ev or {}).get("unit"),
                "book_paise": book,
                "arithmetic_paise": arithmetic,
                "arithmetic_misstatement_paise": (
                    book - arithmetic if result["outcome"] == "FINDING" else 0
                ),
                "outcome": result["outcome"],
                "amount_cell": (amount_ev or {}).get("cell_ref"),
                "amount_evidence_id": (amount_ev or {}).get("evidence_id"),
                "evidence_ids": list(result.get("evidence_ids", [])),
            })
        elif result["check_id"] == "R-BOQ-02":
            if "stated_paise" in details:
                finding = finding_by_result.get(result["result_id"])
                stated_total = {
                    "result_id": result["result_id"],
                    "finding_id": finding["finding_id"] if finding else None,
                    "outcome": result["outcome"],
                    "stated_paise": int(details["stated_paise"]),
                    "computed_paise": int(details.get("computed_paise", 0)),
                    "delta_paise": int(details.get("delta_paise", 0)),
                    "cell": details.get("stated_total_cell"),
                    "worksheet": details.get("worksheet"),
                    "evidence_ids": list(result.get("evidence_ids", []))[:1],
                }
            for group in details.get("duplicate_groups") or []:
                finding = finding_by_result.get(result["result_id"])
                duplicate_groups.append({
                    **group,
                    "result_id": result["result_id"],
                    "finding_id": finding["finding_id"] if finding else None,
                })

    items.sort(key=lambda item: item["row_number"])
    return {
        "worksheet": worksheet,
        "items": items,
        "excluded": excluded,
        "book_value_paise": sum(max(item["book_paise"], 0) for item in items),
        "item_count": len(items),
        "stated_total": stated_total,
        "duplicate_groups": duplicate_groups,
    }
