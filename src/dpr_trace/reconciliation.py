"""Reconcile extracted rows to check results, and prove absences.

Everything here is computed from the persisted run package plus the active
scope manifest — no counts are typed into the UI. The view answers the two
questions a reviewer does arithmetic on: where did the extracted rows go, and
how do we know a record is really absent rather than merely unextracted.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

PAIR_CHECKS = {"R-CH-01", "R-ST-01", "R-PR-01"}
TABLE_CHECKS = {"R-COV-01", "R-CNT-01", "R-COMP-01", "R-CODE-01"}
WORKBOOK_CHECKS = {"R-BOQ-01", "R-BOQ-02"}


def build_reconciliation(
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Stage-by-stage accounting from evidence records to check results."""
    results = package["check_results"]
    evidence = package["evidence"]

    structure_evidence = [
        item for item in evidence
        if item.get("table_id") and not item.get("worksheet_name")
    ]
    workbook_evidence = [item for item in evidence if item.get("worksheet_name")]

    tables_by_id = {t["table_id"]: t for t in scope_manifest.get("tables", [])}
    compared_table_ids = set()
    for group in scope_manifest.get("comparisons", []):
        compared_table_ids.add(group["left_table_id"])
        compared_table_ids.add(group["right_table_id"])
    compared_rows = [
        item for item in structure_evidence
        if item["table_id"] in compared_table_ids
    ]

    pair_results = [r for r in results if r["check_id"] in PAIR_CHECKS]
    table_results = [r for r in results if r["check_id"] in TABLE_CHECKS]
    workbook_results = [r for r in results if r["check_id"] in WORKBOOK_CHECKS]
    other_results = [
        r for r in results
        if r["check_id"] not in PAIR_CHECKS | TABLE_CHECKS | WORKBOOK_CHECKS
    ]

    stages = [
        {
            "Stage": "Evidence records extracted",
            "Count": len(evidence),
            "Detail": (
                f"{len(structure_evidence)} values from {len(tables_by_id)} "
                f"configured PDF segments · {len(workbook_evidence)} workbook cells"
            ),
        },
        {
            "Stage": "Rows inside compared segments",
            "Count": len(compared_rows),
            "Detail": (
                f"{len(compared_table_ids)} segment pairs feed the "
                "chainage / span / presence comparisons"
            ),
        },
        {
            "Stage": "Pair-comparison checks",
            "Count": len(pair_results),
            "Detail": "Each proposed pair runs chainage, span and presence checks",
        },
        {
            "Stage": "Table-level checks",
            "Count": len(table_results),
            "Detail": "Coverage, declared counts, completeness, clause checks",
        },
        {
            "Stage": "Workbook checks",
            "Count": len(workbook_results),
            "Detail": "Row arithmetic plus workbook integrity",
        },
    ]
    if other_results:
        stages.append({
            "Stage": "Other checks",
            "Count": len(other_results),
            "Detail": ", ".join(sorted({r["check_id"] for r in other_results})),
        })
    accounted = (
        len(pair_results) + len(table_results)
        + len(workbook_results) + len(other_results)
    )
    stages.append({
        "Stage": "Total check results",
        "Count": len(results),
        "Detail": (
            f"{accounted} accounted — pairs + table-level + workbook"
            if accounted == len(results)
            else f"Gap: {len(results) - accounted} results unaccounted"
        ),
    })

    per_rule = [
        {
            "Check": check_id,
            "PASS": sum(r["outcome"] == "PASS" for r in group),
            "FINDING": sum(r["outcome"] == "FINDING" for r in group),
            "NOT_ASSESSED": sum(r["outcome"] == "NOT_ASSESSED" for r in group),
        }
        for check_id, group in sorted(_group_by(results, "check_id").items())
    ]

    not_assessed = [
        {
            "result_id": r["result_id"],
            "rule": r["check_id"],
            "summary": r["summary"],
            "reason": r.get("not_assessed_reason") or r.get("verdict_abstention_reason") or "unspecified",
            "evidence_ids": r.get("evidence_ids", []),
        }
        for r in results
        if r["outcome"] == "NOT_ASSESSED"
    ]

    quality = Counter(item["extraction_quality"] for item in evidence)

    return {
        "stages": stages,
        "per_rule": per_rule,
        "not_assessed": not_assessed,
        "quality_counts": dict(quality),
        "rows_by_table": dict(
            sorted(
                Counter(
                    item["table_id"] for item in structure_evidence
                ).items()
            )
        ),
        "tables_by_id": tables_by_id,
    }


def absence_proof(
    finding: dict[str, Any],
    result: dict[str, Any],
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
) -> dict[str, Any] | None:
    """Prove an unmatched row is absent, not unextracted.

    Finds the comparison's counterpart table, counts extracted rows on both
    sides, and reports whether the cited value occurs in the counterpart's
    extracted rows. All counts come from the run's own evidence.
    """
    evidence_by_id = {e["evidence_id"]: e for e in package["evidence"]}
    present = [
        evidence_by_id[eid]
        for eid in result.get("evidence_ids", [])
        if eid in evidence_by_id and evidence_by_id[eid].get("table_id")
    ]
    if not present:
        return None
    present_row = present[0]
    present_table = present_row["table_id"]

    counterpart = None
    for group in scope_manifest.get("comparisons", []):
        if group["left_table_id"] == present_table:
            counterpart = group["right_table_id"]
            break
        if group["right_table_id"] == present_table:
            counterpart = group["left_table_id"]
            break
    if counterpart is None:
        return None

    tables_by_id = {t["table_id"]: t for t in scope_manifest.get("tables", [])}
    present_rows = [
        e for e in package["evidence"]
        if e.get("table_id") == present_table and e.get("row_id")
    ]
    counterpart_rows = [
        e for e in package["evidence"]
        if e.get("table_id") == counterpart and e.get("row_id")
    ]
    target = present_row.get("normalized_value")
    occurrences = [
        e for e in counterpart_rows
        if target is not None and e.get("normalized_value") == target
    ]
    source_names = {
        s["source_file_id"]: s["file_name"] for s in package["source_files"]
    }
    return {
        "value": present_row.get("raw_value"),
        "normalized_value": target,
        "present_table": present_table,
        "present_display": tables_by_id.get(present_table, {}).get(
            "display_name", present_table
        ),
        "present_count": len({e.get("row_id") for e in present_rows}),
        "counterpart_table": counterpart,
        "counterpart_display": tables_by_id.get(counterpart, {}).get(
            "display_name", counterpart
        ),
        "counterpart_count": len({e.get("row_id") for e in counterpart_rows}),
        "occurrences_in_counterpart": len(occurrences),
        "present_file": source_names.get(present_row["source_file_id"], "?"),
        "present_page": present_row.get("page"),
        "present_locator": present_row.get("locator"),
        "occurrence_locators": [e.get("locator") for e in occurrences],
    }


def _group_by(rows: list[dict], key: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for row in rows:
        out.setdefault(row[key], []).append(row)
    return out
