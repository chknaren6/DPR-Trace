"""EDA figures for the workbench — every value read from the run package.

Each function returns a Plotly figure built from SQLite-backed run data.
Nothing here holds a typed number; if the run changes the charts change.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import plotly.graph_objects as go

GREEN = "#1A7F4B"
ORANGE = "#D97706"
RED = "#DC2626"
GREY = "#6B7280"
AMBER = "#EAB308"
INK = "#111827"

_BASE = dict(
    template="plotly_white",
    font=dict(family="Inter, system-ui, sans-serif", color=INK),
    margin=dict(l=10, r=10, t=36, b=10),
    paper_bgcolor="white",
    plot_bgcolor="white",
)


def _fig(**kwargs) -> go.Figure:
    fig = go.Figure(**kwargs)
    fig.update_layout(**_BASE)
    return fig


def outcome_donut(package: dict[str, Any]) -> go.Figure:
    outcomes = Counter(r["outcome"] for r in package["check_results"])
    total = len(package["check_results"])
    counts = [outcomes["PASS"], outcomes["FINDING"], outcomes["NOT_ASSESSED"]]
    fig = _fig(
        data=[
            go.Pie(
                labels=["PASS", "FINDING", "NOT ASSESSED"],
                values=counts,
                hole=0.62,
                marker=dict(colors=[GREEN, ORANGE, GREY]),
                textinfo="label+value",
                sort=False,
            )
        ]
    )
    fig.update_layout(
        title=f"{total} checks · outcomes",
        annotations=[
            dict(
                text=f"<b>{total}</b><br>checks",
                showarrow=False, font=dict(size=15),
            )
        ],
        showlegend=False,
        height=280,
    )
    return fig


def findings_by_rule(package: dict[str, Any]) -> go.Figure:
    counts = Counter(
        r["check_id"]
        for r in package["check_results"]
        if r["outcome"] == "FINDING"
    )
    rules = sorted(counts)
    fig = _fig(
        data=[
            go.Bar(
                y=rules, x=[counts[r] for r in rules],
                orientation="h", marker_color=ORANGE,
                text=[counts[r] for r in rules], textposition="outside",
            )
        ]
    )
    fig.update_layout(
        title="Findings by check", height=280,
        xaxis=dict(title="findings", rangemode="tozero"),
        yaxis=dict(title=""),
    )
    return fig


def findings_by_source(
    package: dict[str, Any],
) -> go.Figure:
    names = {s["source_file_id"]: s["file_name"] for s in package["source_files"]}
    evidence_by_id = {e["evidence_id"]: e for e in package["evidence"]}
    counts: Counter = Counter()
    for result in package["check_results"]:
        if result["outcome"] != "FINDING":
            continue
        involved = {
            names.get(evidence_by_id[eid]["source_file_id"], "?")
            for eid in result.get("evidence_ids", [])
            if eid in evidence_by_id
        }
        for name in sorted(involved):
            counts[name] += 1
    labels = sorted(counts)
    values = [counts[label] for label in labels]
    fig = _fig(
        data=[
            go.Bar(
                x=labels, y=values,
                marker_color="#0E6E5C",
                text=values, textposition="outside",
            )
        ]
    )
    fig.update_layout(
        title="Findings by document involved", height=280,
        yaxis=dict(title="findings", rangemode="tozero"),
        xaxis=dict(title="", tickfont=dict(size=11)),
    )
    return fig


def findings_by_table(
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
) -> go.Figure:
    tables = {t["table_id"]: t.get("display_name", t["table_id"])
              for t in scope_manifest.get("tables", [])}
    evidence_by_id = {e["evidence_id"]: e for e in package["evidence"]}
    counts: Counter = Counter()
    for result in package["check_results"]:
        if result["outcome"] != "FINDING":
            continue
        for eid in result.get("evidence_ids", []):
            e = evidence_by_id.get(eid)
            if e and e.get("table_id"):
                counts[tables.get(e["table_id"], e["table_id"])] += 1
    top = counts.most_common(8)
    labels = [t for t, _ in top][::-1]
    values = [c for _, c in top][::-1]
    fig = _fig(
        data=[
            go.Bar(
                y=labels, x=values, orientation="h",
                marker_color="#B45309",
                text=values, textposition="outside",
            )
        ]
    )
    fig.update_layout(
        title="Findings by table", height=280,
        xaxis=dict(title="findings", rangemode="tozero"),
        yaxis=dict(title="", tickfont=dict(size=10)),
    )
    return fig


def chainage_profile(
    package: dict[str, Any],
) -> go.Figure | None:
    """Chainage scatter: each structure row, coloured by check outcome."""
    outcome_by_evidence: dict[str, str] = {}
    for result in package["check_results"]:
        for eid in result.get("evidence_ids", []):
            if result["outcome"] == "FINDING":
                outcome_by_evidence[eid] = "FINDING"
            elif result["outcome"] != "NOT_ASSESSED":
                outcome_by_evidence.setdefault(eid, "PASS")
    points = []
    for item in package["evidence"]:
        metres = item.get("normalized_value")
        if item.get("table_id") and isinstance(metres, (int, float)):
            points.append((
                item["table_id"],
                metres,
                outcome_by_evidence.get(item["evidence_id"], "PASS"),
                item.get("locator") or "",
                item.get("raw_value") or "",
            ))
    if not points:
        return None
    colors = {"PASS": GREEN, "FINDING": ORANGE}
    fig = _fig()
    for outcome in ("PASS", "FINDING"):
        rows = [p for p in points if p[2] == outcome]
        if not rows:
            continue
        fig.add_trace(
            go.Scatter(
                x=[p[1] for p in rows],
                y=[p[0] for p in rows],
                mode="markers",
                name=outcome,
                marker=dict(
                    color=colors[outcome],
                    size=9 if outcome == "FINDING" else 6,
                ),
                text=[
                    f"{p[4]} · {p[3]}" for p in rows
                ],
                hovertemplate="%{text}<br>chainage %{x} m<extra></extra>",
            )
        )
    fig.update_layout(
        title="Chainage profile — every extracted value, by outcome",
        height=320,
        xaxis=dict(title="chainage (m)", tickformat=",d"),
        yaxis=dict(title="", tickfont=dict(size=10), automargin=True),
        legend=dict(orientation="h", y=1.12),
    )
    return fig


def quality_bars(package: dict[str, Any]) -> go.Figure:
    counts = Counter(i["extraction_quality"] for i in package["evidence"])
    order = [q for q in ("HIGH", "MEDIUM", "LOW") if counts.get(q)]
    colors = {"HIGH": GREEN, "MEDIUM": AMBER, "LOW": RED}
    fig = _fig(
        data=[
            go.Bar(
                x=order, y=[counts[q] for q in order],
                marker_color=[colors[q] for q in order],
                text=[counts[q] for q in order], textposition="outside",
            )
        ]
    )
    fig.update_layout(
        title="Extraction quality of evidence", height=280,
        yaxis=dict(title="records", rangemode="tozero"),
        xaxis=dict(title=""),
    )
    return fig


def boq_variance(package: dict[str, Any]) -> go.Figure | None:
    rows = [
        r for r in package["check_results"]
        if r["check_id"] == "R-BOQ-01" and (r.get("details") or {}).get(
            "computed_amount"
        )
    ]
    if not rows:
        return None
    labels, deltas, colors_ = [], [], []
    for r in rows:
        d = r["details"]
        try:
            delta = abs(
                float(d["computed_amount"]) - float(d["quantity"]) * float(d["rate"])
            )
        except (KeyError, TypeError, ValueError):
            delta = 0.0
        labels.append(f"{d.get('cell_ref') or d.get('row_id', '?')}")
        deltas.append(delta)
        colors_.append(ORANGE if r["outcome"] == "FINDING" else GREEN)
    fig = _fig(
        data=[go.Bar(x=labels, y=deltas, marker_color=colors_)]
    )
    fig.update_layout(
        title="BOQ row arithmetic — |computed − qty×rate| per row",
        height=280,
        yaxis=dict(title="abs. delta", rangemode="tozero"),
        xaxis=dict(title="row", tickfont=dict(size=10)),
    )
    return fig
