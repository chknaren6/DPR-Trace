"""Engagement cockpit — one call composes the whole assurance view.

``build_assurance`` is the single entry point the console, the Excel
workpaper and the factual-findings report all read, so every surface
shows the same numbers. Each tile carries a RAG level and the computed
figure behind it; the overall level is the worst non-grey tile.
"""

from __future__ import annotations

from typing import Any

from dpr_trace.assurance.assertions import assertion_matrix, issue_register
from dpr_trace.assurance.forensics import forensic_analytics
from dpr_trace.assurance.materiality import compute_materiality, summary_of_differences
from dpr_trace.assurance.sampling import evaluate_sample, plan_sample
from dpr_trace.assurance.seal import content_seal
from dpr_trace.assurance.workflow import derive_state
from dpr_trace.deviation import analyze_deviation
from dpr_trace.stats import run_stats
from dpr_trace.storage import verify_governance_chain

LEVEL_ORDER = {"red": 3, "amber": 2, "green": 1, "grey": 0}


def build_sampling(
    package: dict[str, Any],
    config: dict[str, Any],
    materiality: dict[str, Any],
    vouching: dict[str, dict[str, Any]],
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        plan = plan_sample(package, config, materiality, **(overrides or {}))
    except ValueError as exc:
        plan = {"status": "NOT_ASSESSABLE", "reason": str(exc)}
    return {"plan": plan, "evaluation": evaluate_sample(plan, vouching)}


def build_assurance(
    package: dict[str, Any],
    scope_manifest: dict[str, Any],
    config: dict[str, Any],
    events: list[dict[str, Any]],
    sampling_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    run_id = package["run"]["run_id"]
    seal = content_seal(package)
    chain = verify_governance_chain(events, run_id, seal["root"])
    state = derive_state(events, config)
    stats = run_stats(package, scope_manifest)
    materiality = compute_materiality(package, config)
    sampling = build_sampling(package, config, materiality, state["vouching"], sampling_overrides)
    sad = summary_of_differences(package, config, materiality, sampling)
    forensics = forensic_analytics(package, config)
    deviation = analyze_deviation(package, scope_manifest)
    assertions = assertion_matrix(package, config)
    register = issue_register(package, config, deviation, materiality, sad, state["responses"])
    tiles = _tiles(stats, register, materiality, sad, sampling, forensics, assertions, state, chain)
    overall = max((tile["level"] for tile in tiles), key=lambda level: LEVEL_ORDER[level], default="grey")
    return {
        "run_id": run_id,
        "engagement": {**config["engagement"], "client": config["engagement"].get("client")
                       or package.get("project_reference"), "config_source": config.get("source")},
        "overall_level": overall,
        "headline": _headline(register, sad, sampling, forensics, state),
        "tiles": tiles,
        "seal": seal,
        "chain": chain,
        "state": state,
        "stats": stats,
        "materiality": materiality,
        "sad": sad,
        "sampling": sampling,
        "forensics": forensics,
        "deviation": deviation,
        "assertions": assertions,
        "register": register,
        "sections": config.get("sections", []),
    }


def _tiles(stats, register, materiality, sad, sampling, forensics, assertions, state, chain):
    tiles = []
    undisposed_high = [i for i in register["issues"] if i["rating"] == "High" and not i["disposed"]]
    findings = stats["findings_total"]
    tiles.append({
        "key": "validation",
        "title": "Validation results",
        "value": f"{stats['pass']}/{stats['real_checks']} pass",
        "detail": f"{findings} finding(s) · {register['ratings']['High']} High · "
                  f"{sum(1 for i in register['issues'] if not i['disposed'])} awaiting disposition",
        "level": "green" if not findings else ("red" if undisposed_high else "amber"),
        "route": "findings",
    })
    indicator = sad["indicator"]
    tiles.append({
        "key": "materiality",
        "title": "Materiality & differences",
        "value": f"{sad['utilisation_of_pm_pct']}% of PM" if sad["utilisation_of_pm_pct"] is not None else "n/a",
        "detail": (f"{sad['gross_inr']} accumulated vs PM {materiality['performance_inr']}"
                   if materiality.get("status") == "COMPUTED" else materiality.get("reason", "")),
        "level": {"BELOW_PERFORMANCE_MATERIALITY": "green", "ABOVE_PERFORMANCE_MATERIALITY": "amber",
                  "ABOVE_OVERALL_MATERIALITY": "red"}.get(indicator, "grey"),
        "route": "materiality",
    })
    plan, evaluation = sampling["plan"], sampling["evaluation"]
    conclusion = evaluation.get("conclusion", "")
    if plan.get("status") != "PLANNED":
        level, value, detail = "grey", "n/a", plan.get("reason", "")
    else:
        level = "green" if conclusion == "SUPPORTS" else "red" if conclusion.startswith("DOES_NOT") else "amber"
        value = f"{evaluation['vouched']}/{plan['selected_items']} vouched"
        detail = (f"n={plan['planned_sample_size']} · J={plan['interval_inr'] or '100%'} · "
                  f"UML {evaluation['overstatement']['upper_limit_inr']} vs TM {plan['tolerable_inr']}")
    tiles.append({"key": "sampling", "title": "Audit sampling (MUS)", "value": value,
                  "detail": detail, "level": level, "route": "sampling"})
    if forensics.get("status") == "TESTED":
        first = forensics["benford_first_digit"]
        red = sum(1 for ind in forensics["indicators"] if ind["level"] == "red")
        amber = sum(1 for ind in forensics["indicators"] if ind["level"] == "amber")
        value = f"{red} red · {amber} amber" if red or amber else "No indicators"
        benford = (f"Benford {first['conformity'].lower()}" if first["status"] == "TESTED"
                   else "Benford not run (small population)")
        tiles.append({"key": "forensics", "title": "Forensic analytics", "value": value,
                      "detail": f"{benford} · {len(forensics['indicators'])} tests over "
                                f"{forensics['population_items']} amounts",
                      "level": forensics["overall_level"], "route": "forensics"})
    else:
        tiles.append({"key": "forensics", "title": "Forensic analytics", "value": "n/a",
                      "detail": forensics.get("reason", ""), "level": "grey", "route": "forensics"})
    statuses = [row["status"] for row in assertions["rows"]]
    tiles.append({
        "key": "assertions",
        "title": "Assertion coverage",
        "value": f"{assertions['covered']}/{assertions['total']} covered",
        "detail": f"{statuses.count('EXCEPTIONS')} with exceptions · {statuses.count('NOT_COVERED')} not covered",
        "level": "green" if all(s == "COVERED" for s in statuses) else "amber",
        "route": "issues",
    })
    tiles.append({
        "key": "review",
        "title": "Review & sign-off",
        "value": f"{state['signoffs_done']}/{state['signoffs_total']} signed",
        "detail": f"{state['status'].replace('_', ' ').title()} · {state['open_notes']} open review note(s)",
        "level": "green" if state["locked"] else ("grey" if state["status"] == "FIELDWORK" else "amber"),
        "route": "signoff",
    })
    tiles.append({
        "key": "integrity",
        "title": "File integrity",
        "value": "Chain verified" if chain["ok"] else "CHAIN BROKEN",
        "detail": (f"{chain['events']} ledger entr{'y' if chain['events'] == 1 else 'ies'} anchored to the "
                   "content seal" if chain["ok"] else f"{chain['reason']} at entry {chain['broken_at']}"),
        "level": "green" if chain["ok"] else "red",
        "route": "signoff",
    })
    return tiles


def _headline(register, sad, sampling, forensics, state) -> str:
    parts = [f"{register['ratings']['High']} High / {register['ratings']['Medium']} Medium / "
             f"{register['ratings']['Low']} Low observations"]
    if sad["utilisation_of_pm_pct"] is not None:
        parts.append(f"differences at {sad['utilisation_of_pm_pct']}% of performance materiality")
    evaluation = sampling["evaluation"]
    if sampling["plan"].get("status") == "PLANNED":
        parts.append(f"{evaluation['vouched']} of {sampling['plan']['selected_items']} sampled items vouched")
    if forensics.get("status") == "TESTED":
        red = sum(1 for ind in forensics["indicators"] if ind["level"] == "red")
        parts.append(f"{red} red forensic indicator(s)")
    parts.append(state["status"].replace("_", " ").lower())
    return " · ".join(parts)
