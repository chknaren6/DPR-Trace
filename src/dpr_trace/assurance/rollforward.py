"""Roll-forward — status of prior findings across two runs.

A revised DPR is a new set of source bytes, so evidence and result IDs
change. Findings are therefore matched across runs by a *location
fingerprint* — the rule plus the cited table/row, worksheet item or
declared-count group — which survives a re-issue of the documents. The
comparison answers the standing agenda item of every follow-up review:
which prior findings were resolved, which persist, and what is new.

Fingerprints are heuristic by design and disclosed as such: a row that
is renumbered in the revision can appear as one resolved and one new
finding rather than as a persisting one.
"""

from __future__ import annotations

from typing import Any


def _norm(text: Any) -> str:
    return " ".join(str(text or "").casefold().split())


def fingerprint(finding: dict[str, Any], result: dict[str, Any], evidence_by_id: dict[str, dict]) -> str:
    rule = result.get("check_id") or finding.get("rule_id") or "?"
    details = result.get("details") or {}
    if details.get("unmatched_row"):
        row = details["unmatched_row"]
        return f"{rule}|unmatched|{row.get('table_id')}|{_norm(row.get('raw_value'))}"
    if rule == "R-BOQ-01":
        return (f"{rule}|{_norm(details.get('worksheet'))}|{_norm(details.get('item_identifier'))}|"
                f"{_norm(details.get('description'))[:80]}")
    if rule == "R-BOQ-02":
        kind = "stated_total" if "stated_total" in details else "duplicates"
        return f"{rule}|{kind}|{_norm(details.get('worksheet'))}"
    if rule == "R-CNT-01":
        ids = sorted(str(d.get("count_id") or d.get("display_name")) for d in details.get("declared") or [])
        return f"{rule}|{'+'.join(ids) or _norm(result.get('summary'))}"
    if rule == "R-TXT-01":
        return f"{rule}|{_norm(details.get('source'))}"
    if rule == "R-CODE-01":
        spec = details.get("spec") or {}
        return f"{rule}|{_norm(details.get('parameter') or spec.get('parameter') or result.get('summary'))}"
    locations = sorted(
        f"{evidence_by_id[eid].get('table_id')}:{evidence_by_id[eid].get('row_id')}"
        for eid in result.get("evidence_ids", [])
        if eid in evidence_by_id and evidence_by_id[eid].get("table_id")
    )
    if locations:
        return f"{rule}|{'+'.join(locations)}"
    return f"{rule}|{_norm(result.get('summary'))}"


def _index(package: dict[str, Any]) -> dict[str, dict[str, Any]]:
    evidence_by_id = {e["evidence_id"]: e for e in package.get("evidence", [])}
    result_by_id = {r["result_id"]: r for r in package.get("check_results", [])}
    out: dict[str, dict[str, Any]] = {}
    for finding in package.get("findings", []):
        result = result_by_id.get(finding["result_id"], {})
        key = fingerprint(finding, result, evidence_by_id)
        suffix = 2
        unique = key
        while unique in out:
            unique = f"{key}#{suffix}"
            suffix += 1
        out[unique] = {
            "fingerprint": unique,
            "finding_id": finding["finding_id"],
            "rule_id": result.get("check_id"),
            "summary": result.get("summary"),
            "severity": finding.get("severity"),
            "review_status": finding.get("review_status"),
        }
    return out


def _outcomes(package: dict[str, Any]) -> dict[str, int]:
    counts = {"PASS": 0, "FINDING": 0, "NOT_ASSESSED": 0}
    for result in package.get("check_results", []):
        counts[result["outcome"]] = counts.get(result["outcome"], 0) + 1
    return counts


def compare_runs(base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    prior = _index(base)
    current = _index(target)
    resolved, persisting, new = [], [], []
    for key, item in prior.items():
        if key in current:
            now = current[key]
            persisting.append({
                **item,
                "current_finding_id": now["finding_id"],
                "current_summary": now["summary"],
                "current_severity": now["severity"],
                "severity_changed": now["severity"] != item["severity"],
                "status": "PERSISTING",
            })
        else:
            resolved.append({**item, "status": "RESOLVED"})
    for key, item in current.items():
        if key not in prior:
            new.append({**item, "status": "NEW"})
    base_sources = {s["file_hash"]: s["file_name"] for s in base.get("source_files", [])}
    target_sources = {s["file_hash"]: s["file_name"] for s in target.get("source_files", [])}
    total_prior = len(prior)
    return {
        "base_run": {"run_id": base["run"]["run_id"], "timestamp": base["run"]["timestamp"],
                     "outcomes": _outcomes(base), "findings": total_prior},
        "target_run": {"run_id": target["run"]["run_id"], "timestamp": target["run"]["timestamp"],
                       "outcomes": _outcomes(target), "findings": len(current)},
        "resolved": resolved,
        "persisting": persisting,
        "new": new,
        "clearance_rate_pct": round(100 * len(resolved) / total_prior, 1) if total_prior else None,
        "sources": {
            "unchanged": sorted(set(base_sources) & set(target_sources)).__len__(),
            "revised_or_new": sorted(target_sources[h] for h in set(target_sources) - set(base_sources)),
            "retired": sorted(base_sources[h] for h in set(base_sources) - set(target_sources)),
        },
        "same_project": base.get("project_reference") == target.get("project_reference"),
        "method": "Findings matched by location fingerprint (rule + cited table/row, worksheet item or count group).",
    }
