"""Deviation intelligence — turn a findings list into a decision view.

Deterministic grouping, scoring and prioritisation. An LLM may rephrase
the narration through ``llm.agent``, but it never decides groups, counts,
severities or fix order — those are computed here from the run package
and scope manifest only.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Any

from dpr_trace.stats import run_stats


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _chainage_delta(result: dict[str, Any], evidence_by_id: dict) -> Decimal | None:
    values = [
        _decimal(evidence_by_id[eid].get("normalized_value"))
        for eid in result.get("evidence_ids", [])
        if eid in evidence_by_id
    ]
    values = [v for v in values if v is not None]
    if len(values) >= 2:
        return abs(values[0] - values[1])
    return None


def _pattern_key(
    result: dict[str, Any],
    evidence_by_id: dict,
    tables_by_id: dict,
) -> str:
    details = result.get("details") or {}
    check = result["check_id"]
    if check == "R-PR-01":
        counterpart = details.get("counterpart_table_id") or "unknown"
        return f"present_absent:{counterpart}"
    if check == "R-CNT-01":
        return "declared_count"
    if check == "R-CH-01":
        delta = _chainage_delta(result, evidence_by_id)
        # Fixed-point, so a 10 m delta keys as "10m", never "1E+1m".
        bucket = format(delta.normalize(), "f") if delta is not None else "unknown"
        return f"chainage_delta:{bucket}m"
    if check == "R-BOQ-02":
        if "stated_total" in details:
            return "boq_stated_total"
        if "duplicate" in (result.get("summary") or "").lower():
            return "boq_duplicate_item"
        return "boq_integrity"
    return check


CHECK_PATTERN_LABELS = {
    "R-BOQ-01": "Quantity × rate arithmetic differences",
    "R-ST-01": "Span arrangement mismatches",
    "R-CODE-01": "Specification limit breaches",
    "R-TXT-01": "Pages without a readable text layer",
    "R-COV-01": "Table coverage gaps",
    "R-CNT-01": "Declared totals disagree with detail rows",
    "R-CH-01": "Chainage mismatches",
    "R-PR-01": "Records missing from one document",
}


def _pattern_label(
    key: str, members: list[dict], tables_by_id: dict,
) -> str:
    """Reviewer-facing pattern name — never a raw key or rule code."""
    kind, _, param = key.partition(":")
    if kind == "present_absent":
        table = tables_by_id.get(param, {})
        return f"Records absent from {table.get('display_name', param)}"
    if kind == "declared_count":
        return "Declared totals disagree with detail rows"
    if kind == "chainage_delta":
        if param.startswith("unknown"):
            return "Rows with no counterpart in the other document"
        return f"Chainage shifts of {param.removesuffix('m')} m"
    if kind == "boq_stated_total":
        return "Stated workbook total differs from the computed sum"
    if kind == "boq_duplicate_item":
        return "Duplicate workbook items"
    if kind == "boq_integrity":
        return "Workbook integrity exceptions"
    return CHECK_PATTERN_LABELS.get(kind, kind)


def _priority(members: list[dict]) -> str:
    """Generic fix order: volume of findings, record gaps, then singles."""
    count = len(members)
    impacts = {m["finding"]["impact_type"] for m in members}
    if count >= 3 or ("Record-Completeness" in impacts and count >= 2):
        return "P1"
    if count == 2:
        return "P2"
    return "P3"


def _fix_text(
    key: str,
    members: list[dict],
    tables_by_id: dict,
    source_names: dict[str, str],
) -> tuple[str, str]:
    """(fix_text, impact_line) — all tokens drawn from finding metadata."""
    kind, _, param = key.partition(":")
    first = members[0]["result"]
    details = first.get("details") or {}
    n = len(members)

    if kind == "present_absent":
        unmatched = details.get("unmatched_row") or {}
        present_table = unmatched.get("table_id", "")
        present = tables_by_id.get(present_table, {})
        counterpart = tables_by_id.get(param, {})
        values = [
            (m["result"].get("details") or {}).get("unmatched_row", {}).get("raw_value")
            for m in members
        ]
        values = [v for v in values if v]
        fix = (
            f"{present.get('display_name', present_table)} lists {n} record(s) "
            f"({', '.join(values)}) absent from "
            f"{counterpart.get('display_name', param)}. Establish which document "
            "governs, restore the missing records or correct the schedule, "
            "then re-run R-PR-01."
        )
        impact = (
            "If unresolved, the two documents go to construction disagreeing on "
            "which structures exist — risk of an unpriced or unlocated structure."
        )
        return fix, impact

    if kind == "declared_count":
        conflicts = []
        for member in members:
            for declared in (
                (member["result"].get("details") or {}).get("declared") or []
            ):
                conflicts.append(
                    f"{declared.get('display_name', declared.get('count_id'))} "
                    f"= {declared.get('declared_total')}"
                )
        fix = (
            f"Reconcile declared totals ({'; '.join(conflicts)}) against the "
            "detail rows in scope; update the inconsistent summary table and "
            "re-run R-CNT-01."
        )
        impact = (
            "A summary table that disagrees with its own detail rows propagates "
            "the wrong count into appraisal and estimate preparation."
        )
        return fix, impact

    if kind == "chainage_delta" and str(param).startswith("unknown"):
        fix = (
            f"Trace {n} row(s) that have no counterpart in the other document; "
            "confirm whether each structure is missing, renumbered or "
            "mislocated, update the non-governing document (and GAD if "
            "required), then re-run R-CH-01."
        )
        impact = (
            "A structure listed in only one governing document is either "
            "omitted from the other or recorded at an irreconcilable location."
        )
        return fix, impact

    if kind == "chainage_delta":
        fix = (
            f"Confirm the governing chainage for {n} candidate pair(s) showing "
            f"{param} deltas; update the non-governing document (and GAD if "
            "required), then re-run R-CH-01."
        )
        impact = (
            "If the delta is a real shift, the two documents describe the same "
            "structure at different locations — risk of a mislocated structure."
        )
        return fix, impact

    if kind == "boq_stated_total":
        fix = (
            f"Reconcile stated total {details.get('stated_total_cell', '?')} on "
            f"worksheet {details.get('worksheet', '?')} against the sum of "
            f"{details.get('item_rows_summed', '?')} item rows; confirm whether "
            "the source workbook carries rounding, then re-run R-BOQ-02."
        )
        impact = (
            "A stated total that disagrees with its items, even marginally, "
            "undermines the estimate's internal arithmetic."
        )
        return fix, impact

    return (
        f"Review {n} finding(s) under {first['check_id']} with the design team "
        f"and re-run {first['check_id']}.",
        "Unresolved inconsistencies propagate into appraisal decisions.",
    )


def _internal_conflicts(
    result: dict[str, Any],
) -> list[dict[str, Any]]:
    """Detect a document contradicting its own detail rows.

    For declared-count findings, each declared entry names a role and a
    total; ``detail_counts_by_role`` holds the pipeline's own row count
    for the same role. A declared total that differs from its own
    document's detail rows is an internal contradiction — computed, not
    keyed to any structure type.
    """
    details = result.get("details") or {}
    detail_counts = details.get("detail_counts_by_role") or {}
    conflicts = []
    for declared in details.get("declared") or []:
        role = declared.get("role")
        detail_count = detail_counts.get(role)
        if (
            detail_count is not None
            and declared.get("declared_total") is not None
            and int(declared["declared_total"]) != int(detail_count)
        ):
            conflicts.append({
                "role": role,
                "declared_display": declared.get(
                    "display_name", declared.get("count_id")
                ),
                "declared_total": declared["declared_total"],
                "detail_count": detail_count,
                "evidence_id": declared.get("evidence_id"),
            })
    return conflicts


def _fix_preview(
    key: str,
    members: list[dict],
    tables_by_id: dict,
    evidence_by_id: dict,
) -> list[dict[str, str]]:
    """Before/after rows per group — computed from evidence, never picked.

    Where two values disagree the preview always shows both options; the
    tool never decides which document governs.
    """
    kind, _, param = key.partition(":")
    rows: list[dict[str, str]] = []

    if kind == "present_absent":
        counterpart = tables_by_id.get(param, {})
        for member in members:
            unmatched = (member["result"].get("details") or {}).get(
                "unmatched_row", {}
            )
            rows.append({
                "Location": counterpart.get("display_name", param),
                "Current": f"no row for {unmatched.get('raw_value', '?')}",
                "Proposed": (
                    f"add record {unmatched.get('raw_value', '?')} from "
                    f"{unmatched.get('table_id', '?')} row "
                    f"{unmatched.get('row_id', '?')} — or confirm the "
                    "schedule overstates"
                ),
                "After fix": "R-PR-01 PASS on re-run",
            })
    elif kind == "declared_count":
        for member in members:
            details = member["result"].get("details") or {}
            detail_counts = details.get("detail_counts_by_role") or {}
            for declared in details.get("declared") or []:
                role = declared.get("role")
                detail = detail_counts.get(role, "?")
                rows.append({
                    "Location": declared.get(
                        "display_name", declared.get("count_id", "?")
                    ),
                    "Current": f"declares {declared.get('declared_total')}",
                    "Proposed": (
                        f"either update declared to match detail rows ({detail}) "
                        f"or fix the detail rows — the document must pick one"
                    ),
                    "After fix": "R-CNT-01 PASS on re-run",
                })
    elif kind == "chainage_delta":
        for member in members:
            values = [
                evidence_by_id[eid]
                for eid in member["result"].get("evidence_ids", [])
                if eid in evidence_by_id
            ]
            raws = [str(v.get("raw_value", "?")) for v in values]
            locators = [str(v.get("locator", "?")) for v in values]
            if len(raws) >= 2:
                rows.append({
                    "Location": " / ".join(locators),
                    "Current": f"{raws[0]} vs {raws[1]}",
                    "Proposed": (
                        f"confirm governing chainage — either {raws[0]} or "
                        f"{raws[1]}; update the non-governing document. The "
                        "tool does not pick."
                    ),
                    "After fix": "R-CH-01 PASS on re-run",
                })
    elif kind == "boq_stated_total":
        for member in members:
            details = member["result"].get("details") or {}
            rows.append({
                "Location": (
                    f"{details.get('worksheet', '?')} "
                    f"cell {details.get('stated_total_cell', '?')}"
                ),
                "Current": (
                    details.get("stated_inr")
                    or f"{details.get('stated_total', '?')}"
                ),
                "Proposed": (
                    f"if the delta is real, update stated total to computed "
                    f"{details.get('computed_inr') or details.get('computed_total', '?')} "
                    "— or confirm carried-over rounding in the workbook"
                ),
                "After fix": "R-BOQ-02 PASS on re-run",
            })
    return rows


def analyze_deviation(
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Group findings, score concentration, order fixes — all from the run."""
    evidence_by_id = {e["evidence_id"]: e for e in package["evidence"]}
    tables_by_id = {t["table_id"]: t for t in scope_manifest.get("tables", [])}
    source_names = {s["source_file_id"]: s["file_name"] for s in package["source_files"]}
    result_by_id = {r["result_id"]: r for r in package["check_results"]}

    groups: dict[str, dict[str, Any]] = {}
    for finding in package["findings"]:
        result = result_by_id.get(finding["result_id"], {})
        key = _pattern_key(result, evidence_by_id, tables_by_id)
        group = groups.setdefault(key, {"key": key, "members": []})
        group["members"].append({"finding": finding, "result": result})

    out_groups = []
    for key, group in groups.items():
        members = group["members"]
        sources = sorted(
            {
                source_names.get(e["source_file_id"], "?")
                for m in members
                for eid in m["result"].get("evidence_ids", [])
                for e in [evidence_by_id.get(eid)]
                if e
            }
        )
        tables = sorted(
            {
                e["table_id"]
                for m in members
                for eid in m["result"].get("evidence_ids", [])
                for e in [evidence_by_id.get(eid)]
                if e and e.get("table_id")
            }
        )
        fix, impact = _fix_text(key, members, tables_by_id, source_names)
        internal = [
            conflict
            for m in members
            for conflict in _internal_conflicts(m["result"])
        ]
        out_groups.append({
            "key": key,
            "label": _pattern_label(key, members, tables_by_id),
            "priority": _priority(members),
            "count": len(members),
            "finding_ids": [m["finding"]["finding_id"] for m in members],
            "rules": sorted({m["result"]["check_id"] for m in members}),
            "severities": sorted({m["finding"]["severity"] for m in members}),
            "sources_involved": sources,
            "tables_involved": tables,
            "example_summary": members[0]["result"].get("summary", ""),
            "fix_text": fix,
            "impact_line": impact,
            "internal_conflicts": internal,
            "fix_preview": _fix_preview(
                key, members, tables_by_id, evidence_by_id
            ),
        })
    order = {"P1": 0, "P2": 1, "P3": 2}
    out_groups.sort(key=lambda g: (order[g["priority"]], -g["count"], g["key"]))

    # Where-are-we-failing score, all from evidence-linked results.
    per_source: Counter = Counter()
    per_table: Counter = Counter()
    per_rule: Counter = Counter()
    internal = 0
    for finding in package["findings"]:
        result = result_by_id.get(finding["result_id"], {})
        per_rule[result.get("check_id", "?")] += 1
        involved = {
            evidence_by_id[eid]["source_file_id"]
            for eid in result.get("evidence_ids", [])
            if eid in evidence_by_id
        }
        for source_id in involved:
            per_source[source_names.get(source_id, source_id)] += 1
        if len(involved) == 1:
            internal += 1
        for eid in result.get("evidence_ids", []):
            e = evidence_by_id.get(eid)
            if e and e.get("table_id"):
                per_table[
                    tables_by_id.get(e["table_id"], {}).get(
                        "display_name", e["table_id"]
                    )
                ] += 1

    findings_total = len(package["findings"])
    top_source = per_source.most_common(1)
    top_table = per_table.most_common(1)
    verdict = ""
    if top_source:
        verdict = (
            f"{top_source[0][0]} is involved in {top_source[0][1]} of "
            f"{findings_total} findings. "
        )
        if top_table:
            verdict += (
                f"Highest concentration: {top_table[0][0]} "
                f"({top_table[0][1]} findings). "
            )
        verdict += f"Fix {top_source[0][0]} first."
    if internal:
        verdict += f" {internal} finding(s) are internal to a single document."

    stats = run_stats(package, scope_manifest)
    grouped = sum(g["count"] for g in out_groups if g["count"] >= 2)
    systemic = sum(1 for g in out_groups if g["count"] >= 2)
    top = out_groups[0] if out_groups else None
    brief = (
        f"{stats['real_checks']} checks · {stats['pass']} PASS · "
        f"{findings_total} findings · {stats['not_assessed']} not assessed"
    )
    if stats["gap_count"]:
        brief += (
            f" · {stats['gap_count']} coverage gap(s) reported separately"
        )
    brief += (
        f". {systemic} systemic pattern(s) cover {grouped} of "
        f"{findings_total} findings. "
    )
    if top:
        brief += (
            f"Highest-leverage fix: {top['label']} — "
            f"{top['count']} finding(s) at once."
        )

    return {
        "groups": out_groups,
        "score": {
            "per_source": dict(per_source),
            "per_table": dict(per_table),
            "per_rule": dict(per_rule),
            "internal_findings": internal,
        },
        "verdict": verdict,
        "brief": brief,
    }
