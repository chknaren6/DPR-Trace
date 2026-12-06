"""Single source of truth for every number shown about a run.

Every KPI, reconciliation row, chart value and exported count is
computed here from the persisted review package — never typed into a
view, never derived two different ways. If a number cannot be computed
it is reported as None, not invented.

Definitions (all counts over the run's own package):

- ``evidence_records``: total Evidence rows for the run — PDF cell
  values plus workbook cells.
- ``workbook_cells``: evidence records carrying ``worksheet_name``.
- ``structure_rows``: distinct (table_id, row_id) pairs among
  non-workbook evidence — the extracted PDF table rows.
- ``rows_in_compared_segments``: structure rows whose table_id joins a
  configured comparison group — the rows eligible for pair matching.
- ``pair_results`` / ``table_results`` / ``workbook_results``: check
  results bucketed by family so the UI can show the arithmetic.
- ``coverage_gap_results``: results emitted by configured
  ``coverage_only_checks`` — they report missing corpora (checklists,
  clause text, workbooks), not checked content. Detected via the
  ``coverage_only`` detail flag stamped at emission; a gap is never
  counted as a real check.
- ``real_results``: everything else — checks that actually compared
  cited values. ``checks_total`` = real + gap, always.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

PAIR_CHECKS = {"R-CH-01", "R-ST-01", "R-PR-01"}
WORKBOOK_CHECKS = {"R-BOQ-01", "R-BOQ-02"}


def run_stats(
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Compute the canonical stat block for one persisted run package."""
    evidence = package["evidence"]
    results = package["check_results"]
    findings = package["findings"]
    result_by_id = {r["result_id"]: r for r in results}

    workbook_cells = [e for e in evidence if e.get("worksheet_name")]
    structure_rows = {
        (e["table_id"], e["row_id"])
        for e in evidence
        if e.get("table_id") and e.get("row_id") and not e.get("worksheet_name")
    }
    compared_table_ids = {
        group[side]
        for group in scope_manifest.get("comparisons", [])
        for side in ("left_table_id", "right_table_id")
    }
    rows_in_compared = {
        pair for pair in structure_rows if pair[0] in compared_table_ids
    }

    coverage_gap_results = [
        r for r in results if (r.get("details") or {}).get("coverage_only")
    ]
    real_results = [r for r in results if r not in coverage_gap_results]
    gap_specs = {
        spec["check_id"]: spec
        for spec in scope_manifest.get("coverage_only_checks", [])
    }
    gaps = [
        {
            "check_id": r["check_id"],
            "label": gap_specs.get(r["check_id"], {}).get(
                "label", r["check_id"]
            ),
            "reason": r.get("not_assessed_reason")
            or r.get("verdict_abstention_reason")
            or (r.get("details") or {}).get("reason"),
            "summary": r["summary"],
        }
        for r in coverage_gap_results
    ]

    real_outcomes = Counter(r["outcome"] for r in real_results)
    pair_results = [r for r in real_results if r["check_id"] in PAIR_CHECKS]
    workbook_results = [
        r for r in real_results if r["check_id"] in WORKBOOK_CHECKS
    ]
    table_results = [
        r
        for r in real_results
        if r["check_id"] not in PAIR_CHECKS | WORKBOOK_CHECKS
    ]

    checks_by_rule = {
        check_id: dict(Counter(r["outcome"] for r in group))
        for check_id, group in _by(results, "check_id").items()
    }
    findings_by_rule = Counter(
        result_by_id.get(f["result_id"], {}).get("check_id", "?")
        for f in findings
    )
    findings_by_severity = Counter(f["severity"] for f in findings)

    return {
        "run_id": package["run"]["run_id"],
        "evidence_records": len(evidence),
        "workbook_cells": len(workbook_cells),
        "structure_rows": len(structure_rows),
        "structure_evidence_values": len(evidence) - len(workbook_cells),
        "rows_in_compared_segments": len(rows_in_compared),
        "compared_table_ids": sorted(compared_table_ids),
        "results_total": len(results),
        "real_checks": len(real_results),
        "coverage_gaps": gaps,
        "gap_count": len(coverage_gap_results),
        "pair_results": len(pair_results),
        "table_results": len(table_results),
        "workbook_results": len(workbook_results),
        "pass": real_outcomes["PASS"],
        "finding": real_outcomes["FINDING"],
        "not_assessed": real_outcomes["NOT_ASSESSED"],
        "checks_by_rule": checks_by_rule,
        "findings_total": len(findings),
        "findings_by_rule": dict(findings_by_rule),
        "findings_by_severity": dict(findings_by_severity),
        "profile": package["run"].get("profile") or {},
        "project_reference": package.get("project_reference"),
        "rule_pack_version": package["run"].get("rule_pack_version"),
    }


def get_run_stats(
    run_id: str,
    database_path: str | Path,
    scope_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Load a persisted run from SQLite and compute its stat block."""
    from dpr_trace.storage import load_review_package  # noqa: PLC0415

    package = load_review_package(Path(database_path), run_id)
    return run_stats(package, scope_manifest)


def _by(rows: list[dict], key: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for row in rows:
        out.setdefault(row[key], []).append(row)
    return out
