"""Reconcile extracted rows to check results, and prove absences.

Every count comes from ``stats.run_stats`` — the single source of truth —
plus the active scope manifest. The view answers the two questions a
reviewer does arithmetic on: where did the extracted rows go, and how do
we know a record is really absent rather than merely unextracted.

Absence is always reported relative to the anchored scope: the proof
lists every segment searched and states that unanchored pages were not
searched. It never claims a whole-document absence.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from dpr_trace.stats import run_stats


def build_reconciliation(
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Stage-by-stage accounting from evidence records to check results."""
    stats = run_stats(package, scope_manifest)
    evidence = package["evidence"]

    structure_evidence = [
        item for item in evidence
        if item.get("table_id") and not item.get("worksheet_name")
    ]

    stages = [
        {
            "Stage": "Evidence records extracted",
            "Count": stats["evidence_records"],
            "Detail": (
                f"{stats['structure_evidence_values']} values from "
                f"{len(scope_manifest.get('tables', []))} configured PDF "
                f"segments · {stats['workbook_cells']} workbook cells"
            ),
        },
        {
            "Stage": "Structure table rows",
            "Count": stats["structure_rows"],
            "Detail": (
                f"distinct rows across configured segments; "
                f"{stats['rows_in_compared_segments']} sit in the "
                f"{len(stats['compared_table_ids'])} compared segments "
                "that feed pair checks"
            ),
        },
        {
            "Stage": "Pair-comparison checks",
            "Count": stats["pair_results"],
            "Detail": "Each proposed pair runs chainage, span and presence checks",
        },
        {
            "Stage": "Table-level checks",
            "Count": stats["table_results"],
            "Detail": "Coverage and declared-count checks",
        },
        {
            "Stage": "Workbook checks",
            "Count": stats["workbook_results"],
            "Detail": "Row arithmetic plus workbook integrity",
        },
        {
            "Stage": "Real checks (values compared)",
            "Count": stats["real_checks"],
            "Detail": (
                f"{stats['pair_results']} pair + {stats['table_results']} "
                f"table + {stats['workbook_results']} workbook"
                if (
                    stats["pair_results"]
                    + stats["table_results"]
                    + stats["workbook_results"]
                    == stats["real_checks"]
                )
                else "GAP IN ACCOUNTING — stage counts do not sum"
            ),
        },
        {
            "Stage": "Coverage gaps (not checked)",
            "Count": stats["gap_count"],
            "Detail": (
                "Reported separately — a required corpus was absent, "
                "so nothing was compared: "
                + "; ".join(
                    f"{g['check_id']} ({g['reason']})" for g in stats["coverage_gaps"]
                )
                if stats["coverage_gaps"]
                else "None"
            ),
        },
    ]

    not_assessed = [
        {
            "result_id": r["result_id"],
            "rule": r["check_id"],
            "summary": r["summary"],
            "reason": r.get("not_assessed_reason") or r.get("verdict_abstention_reason") or "unspecified",
            "evidence_ids": r.get("evidence_ids", []),
        }
        for r in package["check_results"]
        if r["outcome"] == "NOT_ASSESSED"
    ]

    quality = Counter(item["extraction_quality"] for item in evidence)

    return {
        "stats": stats,
        "stages": stages,
        "not_assessed": not_assessed,
        "quality_counts": dict(quality),
        "rows_by_table": dict(
            sorted(
                Counter(
                    item["table_id"] for item in structure_evidence
                ).items()
            )
        ),
    }


def absence_proof(
    finding: dict[str, Any],
    result: dict[str, Any],
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
) -> dict[str, Any] | None:
    """Show the search behind a missing record — scope-relative, honest.

    Reports how many rows were extracted on each side of the compared
    segment pair and whether the cited value occurs in the counterpart's
    extracted rows. Also lists every other anchored segment in the
    counterpart document so the proof shows exactly what was searched —
    and what was not (unanchored pages are stated as not searched).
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
    present_role = tables_by_id.get(present_table, {}).get("role")
    other_segments_same_doc = [
        tables_by_id[tid].get("display_name", tid)
        for tid, table in tables_by_id.items()
        if table.get("role") != present_role and tid != counterpart
        and table.get("structure_type") == tables_by_id.get(present_table, {}).get(
            "structure_type"
        )
    ]
    other_segments_all = [
        tables_by_id[tid].get("display_name", tid)
        for tid, table in tables_by_id.items()
        if table.get("role") != present_role and tid != counterpart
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
        "other_segments_same_type": other_segments_same_doc,
        "other_anchored_segments": other_segments_all,
        "scope_limit": (
            "Absence is relative to the anchored scope — pages outside "
            "the configured segments were not searched."
        ),
        "present_file": source_names.get(present_row["source_file_id"], "?"),
        "present_page": present_row.get("page"),
        "present_locator": present_row.get("locator"),
        "occurrence_locators": [e.get("locator") for e in occurrences],
    }
