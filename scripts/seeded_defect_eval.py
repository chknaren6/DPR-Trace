"""Seeded-defect evaluation of the DPR Trace validation engine.

Generates synthetic project variants — two one-page structure PDFs and a
cost-estimate workbook, each hash-verified through the same source-manifest
pathway as a real DPR — plants known defects, runs the production
``run_configured_validation`` in-process, and reports:

* **seeded-defect recall** — did the engine flag every planted defect?
* **clean-run precision** — do clean packages produce zero findings?
* **per-check-type recall** — chainage, span, declared counts, BOQ math,
  stated totals, and structure presence.

Every byte is generated data (``SYNTHETIC-ONLY``). Nothing here touches the
NHAI sample, so this report and its JSON/Markdown outputs are publishable.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

import fitz
from openpyxl import Workbook

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from dpr_trace.models import CheckOutcome  # noqa: E402
from dpr_trace.provenance import source_file_from_bytes  # noqa: E402
from dpr_trace.validation import run_configured_validation  # noqa: E402

DEFAULT_REPORT_DIR = REPOSITORY_ROOT / "evaluation"


# --------------------------------------------------------------------------
# Synthetic package factory — mirrors generate_synthetic_demo but parametric
# and fully in-memory so each variant is a fresh, hash-consistent project.
# --------------------------------------------------------------------------


@dataclass
class VariantSpec:
    """Content of one generated project package."""

    name: str
    main_rows: list[tuple[int, str, str]] = field(default_factory=list)
    schedule_rows: list[tuple[int, str, str]] = field(default_factory=list)
    declared_main: int | None = None
    declared_schedule: int | None = None
    boq_items: list[tuple[int, str, float, str, float, str, float]] = field(
        default_factory=list
    )
    boq_stated_total: float = 0.0
    defects: list[dict[str, Any]] = field(default_factory=list)
    # Design parameters printed on the main report and tested by R-CODE-01
    # spec checks: {anchor_label: value}
    design_params: dict[str, float] = field(default_factory=dict)
    spec_checks: list[dict[str, Any]] = field(default_factory=list)
    # When set, the schedule PDF is rasterized (image-only — no text layer).
    rasterize_schedule: bool = False
    # Per-defect state stashed by apply(); markers() resolves from final spec
    # so co-seeded defects cannot leave stale detection markers behind.
    seed_state: dict[str, Any] = field(default_factory=dict)


def _base_spec(name: str, rng: random.Random) -> VariantSpec:
    """A clean, internally consistent project the engine should pass."""
    n = rng.choice((3, 4))
    base_km = rng.randint(10, 60)
    rows = []
    for i in range(1, n + 1):
        chainage = f"{base_km + i}+{rng.randint(100, 900):03d}"
        span = rng.choice(("1x20", "2x30", "3x30", "1x16"))
        rows.append((i, chainage, span))
    qty1 = rng.choice((2.0, 2.5, 3.0, 4.0))
    rate1 = rng.choice((800, 1000, 1200, 1500))
    qty2 = rng.choice((3, 4, 5, 6))
    rate2 = rng.choice((900, 1100, 1300, 1400))
    amount1, amount2 = round(qty1 * rate1, 2), float(qty2 * rate2)
    return VariantSpec(
        name=name,
        main_rows=list(rows),
        schedule_rows=list(rows),
        declared_main=n,
        declared_schedule=n,
        boq_items=[
            (1, "Synthetic embankment filling", qty1, "cum", rate1, "INR/cum", amount1),
            (2, "Synthetic structural concrete", qty2, "cum", rate2, "INR/cum", amount2),
        ],
        boq_stated_total=round(amount1 + amount2, 2),
        design_params={
            "Carriageway width (m):": 7.0,
            "Design speed (km/h):": 100.0,
            "Ruling gradient (%):": 2.5,
        },
        spec_checks=[
            {
                "check_id": "R-CODE-01",
                "label": "Carriageway width compliance",
                "parameter": "carriageway_width",
                "role": "main_report",
                "page": 1,
                "anchor": "Carriageway width (m):",
                "comparator": "gte",
                "limit": [7.0],
                "unit": "m",
                "severity": "Major",
                "clause": {
                    "code": "EVAL:SP:73",
                    "section": "T-3.1",
                    "version": "eval-v1",
                    "text": "Minimum carriageway width for a two-lane highway: 7.0 m",
                },
            },
            {
                "check_id": "R-CODE-01",
                "label": "Design speed compliance",
                "parameter": "design_speed",
                "role": "main_report",
                "page": 1,
                "anchor": "Design speed (km/h):",
                "comparator": "gte",
                "limit": [80.0],
                "unit": "km/h",
                "severity": "Advisory",
                "clause": {
                    "code": "EVAL:SP:73",
                    "section": "T-2.1",
                    "version": "eval-v1",
                    "text": "Minimum design speed for plain terrain: 80 km/h",
                },
            },
            {
                "check_id": "R-CODE-01",
                "label": "Ruling gradient compliance",
                "parameter": "ruling_gradient",
                "role": "main_report",
                "page": 1,
                "anchor": "Ruling gradient (%):",
                "comparator": "lte",
                "limit": [3.3],
                "unit": "%",
                "severity": "Minor",
                "clause": {
                    "code": "EVAL:SP:73",
                    "section": "T-4.2",
                    "version": "eval-v1",
                    "text": "Ruling gradient shall not exceed 3.3 percent",
                },
            },
        ],
    )


def _pdf_bytes(
    title: str,
    rows: list[tuple[int, str, str]],
    declared: int | None,
    design_params: dict[str, float] | None = None,
) -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((48, 48), title, fontsize=14)
    page.insert_text((48, 82), "Sequence  Chainage  Structure  Span Arrangement", fontsize=10)
    for index, (sequence, chainage, arrangement) in enumerate(rows):
        page.insert_text(
            (48, 112 + index * 28),
            f"{sequence}  {chainage}  Synthetic Structure  {arrangement}",
            fontsize=10,
        )
    if declared is not None:
        page.insert_text(
            (48, 300), f"Total number of structures declared: {declared}", fontsize=10
        )
    if design_params:
        page.insert_text((48, 330), "Design Parameters", fontsize=10)
        for offset, (anchor, value) in enumerate(design_params.items()):
            page.insert_text((48, 350 + offset * 18), f"{anchor} {value}", fontsize=10)
    page.insert_text((48, 460), f"End {title}", fontsize=10)
    document.set_metadata({"title": title, "author": "DPR Trace seeded-defect eval"})
    payload = document.tobytes(garbage=4, deflate=True)
    document.close()
    return payload


def _xlsx_bytes(
    items: list[tuple[int, str, float, str, float, str, float]], stated_total: float
) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Abstract"
    sheet.append(["Item No", "Description", "Quantity", "Unit", "Rate", "Per", "Amount"])
    for item in items:
        sheet.append(list(item))
    sheet.append(["Total Rs.", None, None, None, None, None, stated_total])
    for row_number in range(2, len(items) + 3):
        sheet.cell(row_number, 3).number_format = "0.00"
        sheet.cell(row_number, 5).number_format = "#,##0.00"
        sheet.cell(row_number, 7).number_format = "#,##0.00"
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


CHAINAGE_RULE = {
    "rule_id": "R-CH-01",
    "version": "1.0.0",
    "severity_policy_version": "severity-policy-prototype-v1.0",
    "tested_field": "chainage",
    "identity_fields": ["structure_type", "span_arrangement"],
    "supporting_fields": ["sequence_number"],
    "unique_attribute_match": "CONFIRMED_MATCH",
    "ambiguous_attribute_match": "CANDIDATE_MATCH",
    "sequence_pairing": "candidate_only",
    "required_evidence_per_side": 1,
}
SPAN_RULE = {
    "rule_id": "R-ST-01",
    "version": "1.0.0",
    "severity_policy_version": "severity-policy-prototype-v1.0",
    "tested_field": "span_arrangement",
    "identity_fields": ["structure_type", "chainage_m"],
    "unique_attribute_match": "CONFIRMED_MATCH",
    "ambiguous_attribute_match": "CANDIDATE_MATCH",
    "sequence_pairing": "none",
    "required_evidence_per_side": 1,
}
BOQ_RULE = {
    "rule_id": "R-BOQ-01",
    "version": "1.0.0",
    "severity_policy_version": "severity-policy-prototype-v1.0",
    "sheet_name": "Abstract",
    "header_scan_rows": 10,
    "headers": {
        "item_identifier": ["item no"],
        "description": ["description"],
        "quantity": ["quantity"],
        "quantity_unit": ["unit"],
        "rate": ["rate"],
        "rate_unit": ["per"],
        "amount": ["amount"],
    },
    "required_evidence_count": 3,
    "rounding_source": "amount_cell_number_format",
}
BOQ_INTEGRITY_RULE = {
    "rule_id": "R-BOQ-02",
    "version": "1.0.0",
    "severity_policy_version": "severity-policy-prototype-v1.0",
    "stated_total_labels": ["total rs.", "total", "grand total"],
}
COVERAGE_RULE = {
    "rule_id": "R-COV-01",
    "version": "1.0.0",
    "severity_policy_version": "severity-policy-prototype-v1.0",
    "duplicate_severity": "Major",
    "ordering_severity": "Advisory",
}
COUNT_RULE = {
    "rule_id": "R-CNT-01",
    "version": "1.0.0",
    "severity_policy_version": "severity-policy-prototype-v1.0",
}


def _rasterize_pdf(pdf_bytes: bytes) -> bytes:
    """Flatten a PDF to an image-only page — simulates a scanned source."""
    source = fitz.open(stream=pdf_bytes, filetype="pdf")
    rasterized = fitz.open()
    for page in source:
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        new_page = rasterized.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, pixmap=pixmap)
    payload = rasterized.tobytes(garbage=4, deflate=True)
    source.close()
    rasterized.close()
    return payload


def _build_package(
    spec: VariantSpec,
) -> tuple[dict[str, tuple[Any, bytes]], dict[str, Any], dict[str, Any], tuple[Any, bytes]]:
    main_bytes = _pdf_bytes(
        "Eval Main Report Table", spec.main_rows, spec.declared_main, spec.design_params
    )
    sched_bytes = _pdf_bytes(
        "Eval Technical Schedule Table", spec.schedule_rows, spec.declared_schedule
    )
    if spec.rasterize_schedule:
        sched_bytes = _rasterize_pdf(sched_bytes)
    boq_bytes = _xlsx_bytes(spec.boq_items, spec.boq_stated_total)

    main_file = source_file_from_bytes("Eval Main Report.pdf", main_bytes, 1)
    sched_file = source_file_from_bytes("Eval Technical Schedule.pdf", sched_bytes, 1)
    boq_file = source_file_from_bytes("Eval Cost Estimate.xlsx", boq_bytes, 0)

    source_manifest = {
        "schema_version": "dpr-trace-source-manifest-v1.0",
        "sources": [
            {
                "source_id": "eval_main_report",
                "role": "main_report",
                "file_name": main_file.file_name,
                "sha256": sha256(main_bytes).hexdigest(),
                "page_count": 1,
            },
            {
                "source_id": "eval_technical_schedule",
                "role": "schedule_b",
                "file_name": sched_file.file_name,
                "sha256": sha256(sched_bytes).hexdigest(),
                "page_count": 1,
            },
        ],
        "inventory": [
            {
                "source_id": "eval_cost_estimate",
                "file_name": boq_file.file_name,
                "sha256": sha256(boq_bytes).hexdigest(),
                "file_type": "xlsx",
                "sheet_names": ["Abstract"],
                "available_for_optional_validation": True,
                "included_in_default_run": False,
            }
        ],
    }
    scope_manifest = {
        "schema_version": "dpr-trace-scope-v1.0",
        "project_reference": "SEEDED-DEFECT-EVAL",
        "rule_pack_version": "seeded-eval-pack-v1.0",
        "boq_check": {
            "source_inventory_id": "eval_cost_estimate",
            "sheet_name": "Abstract",
            "validation_scope": "Generated arithmetic rows for seeded-defect evaluation",
        },
        "source_ids_by_role": {
            "main_report": "eval_main_report",
            "schedule_b": "eval_technical_schedule",
        },
        "tables": [
            {
                "table_id": "eval_main_structures",
                "role": "main_report",
                "locator_label": "Eval Main Report table",
                "display_name": "Eval Main Report structures",
                "structure_type": "Synthetic Structure",
                "pages": [{
                    "page": 1,
                    "start_after": "Eval Main Report Table",
                    "stop_before": "End Eval Main Report Table",
                    "require_start": True,
                    "require_stop": True,
                }],
            },
            {
                "table_id": "eval_schedule_structures",
                "role": "schedule_b",
                "locator_label": "Eval Technical Schedule table",
                "display_name": "Eval Technical Schedule structures",
                "structure_type": "Synthetic Structure",
                "pages": [{
                    "page": 1,
                    "start_after": "Eval Technical Schedule Table",
                    "stop_before": "End Eval Technical Schedule Table",
                    "require_start": True,
                    "require_stop": True,
                }],
            },
        ],
        "comparisons": [{
            "group_id": "eval_structure_chainage",
            "left_table_id": "eval_main_structures",
            "right_table_id": "eval_schedule_structures",
            "rule_id": "R-CH-01",
            "span_check": True,
            "label": "Eval cross-document chainage comparison",
        }],
        "coverage_check": {"tables": "all"},
        "readability_checks": "all",
        "spec_checks": spec.spec_checks,
        "declared_count_checks": [{
            "group_id": "eval_structure_counts",
            "label": "Eval declared-count consistency",
            "declared": [
                {
                    "count_id": "eval_mr_total",
                    "role": "main_report",
                    "page": 1,
                    "anchor": "Total number of structures declared:",
                    "declared_total": spec.declared_main,
                    "display_name": "Eval Main Report declared total",
                },
                {
                    "count_id": "eval_sb_total",
                    "role": "schedule_b",
                    "page": 1,
                    "anchor": "Total number of structures declared:",
                    "declared_total": spec.declared_schedule,
                    "display_name": "Eval Technical Schedule declared total",
                },
            ],
            "detail_tables": ["eval_main_structures", "eval_schedule_structures"],
        }],
        "coverage_only_checks": [{
            "check_id": "R-COMP-01",
            "rule_version": "1.0.0",
            "label": "Completeness",
            "reason": "NO_EVAL_CHECKLIST_CONFIGURED",
            "summary": "No completeness checklist is configured for the eval package.",
        }],
    }
    source_inputs = {
        "main_report": (main_file, main_bytes),
        "schedule_b": (sched_file, sched_bytes),
    }
    return source_inputs, source_manifest, scope_manifest, (boq_file, boq_bytes)


def _run_variant(spec: VariantSpec) -> dict[str, Any]:
    source_inputs, source_manifest, scope_manifest, boq_input = _build_package(spec)
    started = time.perf_counter()
    bundle = run_configured_validation(
        source_inputs=source_inputs,
        source_manifest=source_manifest,
        scope_manifest=scope_manifest,
        rule_config=CHAINAGE_RULE,
        project_reference=spec.name,
        boq_input=boq_input,
        boq_rule_config=BOQ_RULE,
        boq_integrity_rule_config=BOQ_INTEGRITY_RULE,
        span_rule_config=SPAN_RULE,
        coverage_rule_config=COVERAGE_RULE,
        count_rule_config=COUNT_RULE,
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    findings = [
        {"check_id": r.check_id, "summary": r.summary, "details": r.details}
        for r in bundle.results
        if r.outcome == CheckOutcome.FINDING
    ]
    return {
        "run_id": bundle.run.run_id,
        "elapsed_ms": elapsed_ms,
        "results_count": len(bundle.results),
        "coverage": bundle.coverage,
        "findings": findings,
        "profile": bundle.run.profile,
    }


# --------------------------------------------------------------------------
# Defect library — each seeds one known defect and knows how to detect it.
# --------------------------------------------------------------------------


@dataclass
class Defect:
    defect_type: str
    description: str
    # apply() mutates the spec, stashes any state it needs in spec.seed_state,
    # and returns a human-readable description — or None when no unclaimed
    # target row remains (the defect is skipped, not counted).
    apply: Callable[[VariantSpec, random.Random], str | None]
    # markers() runs AFTER all mutations are applied and returns tokens that
    # must appear inside a FINDING under an accepted check for the defect to
    # count as detected. Both detection shapes count: a drifted value in a
    # comparison finding, or the affected record surfacing as unmatched when
    # a co-seeded defect breaks the identity pair.
    markers: Callable[[VariantSpec], list[str]]
    expected_checks: tuple[str, ...]
    # Package-level defects (e.g. a fully scanned source) cannot co-seed with
    # record-level defects — those would become undetectable by definition.
    exclusive: bool = False


def _chainage_markers(raw: str) -> list[str]:
    km, _, metres = raw.partition("+")
    return [raw, str(int(km) * 1000 + int(metres))]


def _claimed_rows(spec: VariantSpec) -> set[int]:
    return spec.seed_state.setdefault("claimed_rows", set())


def _pick_unclaimed_row(
    spec: VariantSpec, rng: random.Random, allow_first: bool = False
) -> int | None:
    """Row index into schedule_rows not already targeted by another defect."""
    candidates = [
        index for index, row in enumerate(spec.schedule_rows)
        if row[0] not in _claimed_rows(spec) and (allow_first or row[0] != 1)
    ]
    return rng.choice(candidates) if candidates else None


def _d_chainage_drift(spec: VariantSpec, rng: random.Random) -> str | None:
    index = _pick_unclaimed_row(spec, rng)
    if index is None:
        return None
    seq, chainage, span = spec.schedule_rows[index]
    _claimed_rows(spec).add(seq)
    km, metres = (int(part) for part in chainage.split("+"))
    drifted = f"{km}+{min(999, metres + rng.choice((5, 10, 25))):03d}"
    spec.schedule_rows[index] = (seq, drifted, span)
    spec.seed_state["chainage_drift"] = {"seq": seq, "original": chainage}
    return f"row {seq} chainage {chainage} -> {drifted}"


def _m_chainage_drift(spec: VariantSpec) -> list[str]:
    state = spec.seed_state["chainage_drift"]
    final = next(
        (row[1] for row in spec.schedule_rows if row[0] == state["seq"]), None
    )
    markers = _chainage_markers(state["original"])
    if final:
        markers.extend(_chainage_markers(final))
    return markers


def _d_structure_omission(spec: VariantSpec, rng: random.Random) -> str | None:
    index = _pick_unclaimed_row(spec, rng)  # keep sequence 1 anchored
    if index is None:
        return None
    removed = spec.schedule_rows.pop(index)
    spec.seed_state["structure_omission"] = {"seq": removed[0]}
    return f"schedule row {removed[0]} ({removed[1]}) omitted"


def _m_structure_omission(spec: VariantSpec) -> list[str]:
    seq = spec.seed_state["structure_omission"]["seq"]
    # The main-report row left without a counterpart is what surfaces.
    raw = next((row[1] for row in spec.main_rows if row[0] == seq), "")
    return _chainage_markers(raw) if raw else [str(seq)]


def _d_phantom_structure(spec: VariantSpec, rng: random.Random) -> str:
    phantom = (len(spec.schedule_rows) + 1, f"{rng.randint(70, 90)}+500", "1x20")
    spec.schedule_rows.append(phantom)
    _claimed_rows(spec).add(phantom[0])
    spec.seed_state["phantom_structure"] = {"seq": phantom[0]}
    return f"phantom schedule row at {phantom[1]}"


def _m_phantom_structure(spec: VariantSpec) -> list[str]:
    seq = spec.seed_state["phantom_structure"]["seq"]
    raw = next((row[1] for row in spec.schedule_rows if row[0] == seq), "")
    return _chainage_markers(raw) if raw else [str(seq)]


def _d_span_conflict(spec: VariantSpec, rng: random.Random) -> str | None:
    index = _pick_unclaimed_row(spec, rng, allow_first=True)
    if index is None:
        return None
    seq, chainage, span = spec.schedule_rows[index]
    _claimed_rows(spec).add(seq)
    replacement = "1x20" if span != "1x20" else "2x30"
    spec.schedule_rows[index] = (seq, chainage, replacement)
    spec.seed_state["span_conflict"] = {"seq": seq, "original": span}
    return f"row {seq} span {span} -> {replacement} at {chainage}"


def _m_span_conflict(spec: VariantSpec) -> list[str]:
    seq = spec.seed_state["span_conflict"]["seq"]
    row = next((r for r in spec.schedule_rows if r[0] == seq), None)
    if row is None:
        return [spec.seed_state["span_conflict"]["original"]]
    return [row[2], row[1]]  # final span (comparison form) + chainage (unmatched)


def _d_declared_lie(spec: VariantSpec, rng: random.Random) -> str:
    real = len(spec.main_rows)
    spec.declared_main = real + rng.choice((1, 2))
    return f"main report declares {spec.declared_main}, detail rows {real}"


def _m_declared_lie(spec: VariantSpec) -> list[str]:
    return [f'"declared_total": {spec.declared_main}']


def _d_cross_doc_count(spec: VariantSpec, rng: random.Random) -> str:
    spec.declared_schedule = spec.declared_main + 1
    return (
        f"schedule declares {spec.declared_schedule}, "
        f"main report declares {spec.declared_main}"
    )


def _m_cross_doc_count(spec: VariantSpec) -> list[str]:
    return [f'"declared_total": {spec.declared_schedule}']


def _d_boq_amount(spec: VariantSpec, rng: random.Random) -> str:
    index = rng.randrange(len(spec.boq_items))
    no, desc, qty, unit, rate, per, amount = spec.boq_items[index]
    corrupted = round(amount + rng.choice((0.01, 0.05, 1.0, 5.0)), 2)
    spec.boq_items[index] = (no, desc, qty, unit, rate, per, corrupted)
    spec.boq_stated_total = round(
        spec.boq_stated_total - amount + corrupted, 2
    )  # keep total consistent with the lie
    spec.seed_state["boq_amount_drift"] = {"item_no": no}
    return f"BOQ item {no} amount {amount} -> {corrupted} (qty {qty} x rate {rate})"


def _m_boq_amount(spec: VariantSpec) -> list[str]:
    no = spec.seed_state["boq_amount_drift"]["item_no"]
    item = next((r for r in spec.boq_items if r[0] == no), None)
    return [f'"source_amount": "{item[6]:.2f}"'] if item else []


def _d_boq_total(spec: VariantSpec, rng: random.Random) -> str:
    drift = rng.choice((0.01, 0.05, 5.0, 10.0))
    spec.boq_stated_total = round(spec.boq_stated_total + drift, 2)
    return f"stated total drifted by {drift} to {spec.boq_stated_total}"


def _m_boq_total(spec: VariantSpec) -> list[str]:
    computed = round(sum(item[6] for item in spec.boq_items), 2)
    delta_paise = int(round((spec.boq_stated_total - computed) * 100))
    return [f'"delta_paise": {delta_paise}', f"by {abs(delta_paise)} paise"]


def _d_spec_violation(spec: VariantSpec, rng: random.Random) -> str:
    """Push one cited design parameter outside its codified clause limit."""
    check = rng.choice(spec.spec_checks)
    anchor = check["anchor"]
    if check["comparator"] == "gte":
        bad_value = round(float(check["limit"][0]) - rng.choice((0.5, 1.0, 2.0)), 2)
    elif check["comparator"] == "lte":
        bad_value = round(float(check["limit"][0]) + rng.choice((0.5, 1.0, 2.0)), 2)
    else:
        bad_value = round(float(check["limit"][0]) - 1.0, 2)
    spec.design_params[anchor] = bad_value
    spec.seed_state["spec_violation"] = {
        "anchor": anchor,
        "label": check["label"],
        "value": bad_value,
    }
    return f"{check['label']}: cited {bad_value} breaches limit {check['limit']}"


def _m_spec_violation(spec: VariantSpec) -> list[str]:
    state = spec.seed_state["spec_violation"]
    return [f'"cited_value": "{state["value"]}"', state["label"]]


def _d_scanned_page(spec: VariantSpec, rng: random.Random) -> str:
    spec.rasterize_schedule = True
    return "schedule PDF flattened to an image-only scan (no text layer)"


def _m_scanned_page(spec: VariantSpec) -> list[str]:
    return ["Eval Technical Schedule.pdf", "text layer"]


DEFECT_LIBRARY = [
    Defect("chainage_drift", "Chainage differs between Main Report and Schedule B",
           _d_chainage_drift, _m_chainage_drift, ("R-CH-01",)),
    Defect("structure_omission", "Structure present in Main Report, absent in Schedule B",
           _d_structure_omission, _m_structure_omission, ("R-CH-01",)),
    Defect("phantom_structure", "Extra structure row in Schedule B with no counterpart",
           _d_phantom_structure, _m_phantom_structure, ("R-CH-01",)),
    Defect("span_conflict", "Span arrangement differs for the same structure",
           _d_span_conflict, _m_span_conflict, ("R-ST-01", "R-CH-01")),
    Defect("declared_count_lie", "Declared total exceeds the document's own detail rows",
           _d_declared_lie, _m_declared_lie, ("R-CNT-01",)),
    Defect("cross_doc_count_conflict", "Declared totals disagree across documents",
           _d_cross_doc_count, _m_cross_doc_count, ("R-CNT-01",)),
    Defect("boq_amount_drift", "Item amount does not equal quantity x rate",
           _d_boq_amount, _m_boq_amount, ("R-BOQ-01",)),
    Defect("boq_stated_total_drift", "Stated total does not equal item-amount sum",
           _d_boq_total, _m_boq_total, ("R-BOQ-02",)),
    Defect("spec_violation", "Cited design parameter breaches a codified clause limit",
           _d_spec_violation, _m_spec_violation, ("R-CODE-01",)),
    Defect("scanned_page", "Source page arrives scanned/image-only (no text layer)",
           _d_scanned_page, _m_scanned_page, ("R-TXT-01",), exclusive=True),
]


def _detect(defect: dict[str, Any], run: dict[str, Any]) -> bool:
    """A seeded defect is detected when a FINDING under an accepted check
    references the mutated artefact."""
    for finding in run["findings"]:
        if finding["check_id"] not in defect["expected_checks"]:
            continue
        haystack = json.dumps({**finding["details"], "summary": finding["summary"]})
        if any(marker in haystack for marker in defect["markers"]):
            return True
    return False


# --------------------------------------------------------------------------
# Evaluation driver
# --------------------------------------------------------------------------


def evaluate(seeded_runs: int, clean_runs: int, seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    seeded_records: list[dict[str, Any]] = []
    defect_totals: dict[str, dict[str, int]] = {}
    timings: list[float] = []
    result_counts: list[int] = []

    for index in range(seeded_runs):
        spec = _base_spec(f"seeded_{index:03d}", rng)
        chosen = rng.sample(DEFECT_LIBRARY, rng.randint(1, 3))
        exclusive = [d for d in chosen if d.exclusive]
        if exclusive:
            chosen = [exclusive[0]]
        planted: list[dict[str, Any]] = []
        for defect in chosen:
            detail = defect.apply(spec, rng)
            if detail is None:  # target row already claimed by another defect
                continue
            planted.append({
                "defect_type": defect.defect_type,
                "expected_checks": defect.expected_checks,
                "detail": detail,
                "_markers_fn": defect.markers,
            })
        for defect in planted:  # resolve markers only after every mutation lands
            defect["markers"] = defect.pop("_markers_fn")(spec)
        spec.defects = planted
        run = _run_variant(spec)
        timings.append(run["elapsed_ms"])
        result_counts.append(run["results_count"])
        for defect in planted:
            detected = _detect(defect, run)
            stats = defect_totals.setdefault(defect["defect_type"], {"seeded": 0, "detected": 0})
            stats["seeded"] += 1
            stats["detected"] += int(detected)
            defect["detected"] = detected
        seeded_records.append({
            "variant": spec.name,
            "defects": planted,
            "findings_count": len(run["findings"]),
            "elapsed_ms": run["elapsed_ms"],
        })

    clean_records: list[dict[str, Any]] = []
    false_finding_records: list[dict[str, Any]] = []
    for index in range(clean_runs):
        spec = _base_spec(f"clean_{index:03d}", rng)
        run = _run_variant(spec)
        timings.append(run["elapsed_ms"])
        result_counts.append(run["results_count"])
        clean_records.append({
            "variant": spec.name,
            "findings_count": len(run["findings"]),
            "results_count": run["results_count"],
        })
        for finding in run["findings"]:
            false_finding_records.append({"variant": spec.name, **finding})

    seeded_total = sum(item["seeded"] for item in defect_totals.values())
    detected_total = sum(item["detected"] for item in defect_totals.values())
    clean_total = sum(item["results_count"] for item in clean_records)
    per_type = {
        defect_type: {
            "seeded": stats["seeded"],
            "detected": stats["detected"],
            "recall": round(stats["detected"] / stats["seeded"], 4) if stats["seeded"] else None,
        }
        for defect_type, stats in sorted(defect_totals.items())
    }
    return {
        "evaluation": "seeded_defect",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "seed": seed,
        "seeded_variants": seeded_runs,
        "clean_variants": clean_runs,
        "seeded_defects": seeded_total,
        "detected_defects": detected_total,
        "seeded_defect_recall": round(detected_total / seeded_total, 4) if seeded_total else None,
        "clean_checks": clean_total,
        "clean_findings": len(false_finding_records),
        "clean_precision": (
            round((clean_total - len(false_finding_records)) / clean_total, 4)
            if clean_total else None
        ),
        "per_defect_type": per_type,
        "timing": {
            "mean_ms_per_run": round(sum(timings) / len(timings), 2),
            "max_ms_per_run": round(max(timings), 2),
            "mean_checks_per_run": round(sum(result_counts) / len(result_counts), 1),
        },
        "false_findings": false_finding_records,
        "missed_defects": [
            {"variant": rec["variant"], **defect}
            for rec in seeded_records for defect in rec["defects"] if not defect["detected"]
        ],
        "seeded_records": seeded_records,
    }


def _write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# Seeded-defect evaluation — adversarial robustness",
        "",
        f"Generated {report['generated_at']} · seed {report['seed']} · "
        f"{report['seeded_variants']} defect-seeded project variants + "
        f"{report['clean_variants']} clean variants, each run end-to-end "
        "through `run_configured_validation` (the production engine — "
        "manifest hash verification, extraction, matching, checks).",
        "",
        "## Headline metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Seeded defects planted | {report['seeded_defects']} |",
        f"| Seeded defects detected | {report['detected_defects']} |",
        f"| **Seeded-defect recall** | **{report['seeded_defect_recall'] * 100:.1f}%** |",
        f"| Checks on clean variants | {report['clean_checks']} |",
        f"| Findings on clean variants (false positives) | {report['clean_findings']} |",
        f"| **Clean-variant precision** | **{report['clean_precision'] * 100:.1f}%** |",
        f"| Mean run time (1-page + workbook package) | "
        f"{report['timing']['mean_ms_per_run']} ms |",
        "",
        "## Per defect type",
        "",
        "| Defect type | Seeded | Detected | Recall |",
        "| --- | --- | --- | --- |",
    ]
    for defect_type, stats in report["per_defect_type"].items():
        recall = f"{stats['recall'] * 100:.0f}%" if stats["recall"] is not None else "n/a"
        lines.append(f"| {defect_type} | {stats['seeded']} | {stats['detected']} | {recall} |")
    if report["missed_defects"]:
        lines += ["", "## Missed defects", ""]
        for defect in report["missed_defects"]:
            lines.append(
                f"- `{defect['variant']}` {defect['defect_type']}: {defect['detail']}"
            )
    else:
        lines += ["", "No missed defects — every planted error produced a cited finding.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed known defects into generated DPR packages and measure detection."
    )
    parser.add_argument("--seeded-runs", type=int, default=40)
    parser.add_argument("--clean-runs", type=int, default=16)
    parser.add_argument("--seed", type=int, default=20261207)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()

    report = evaluate(args.seeded_runs, args.clean_runs, args.seed)
    args.report_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.report_dir / "seeded_defect_report.json"
    md_path = args.report_dir / "seeded_defect_report.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    _write_markdown(report, md_path)
    print(
        f"seeded recall {report['seeded_defect_recall'] * 100:.1f}% "
        f"({report['detected_defects']}/{report['seeded_defects']}) · "
        f"clean precision {report['clean_precision'] * 100:.1f}% "
        f"({report['clean_findings']} false findings over {report['clean_checks']} checks) "
        f"· mean {report['timing']['mean_ms_per_run']} ms/run"
    )
    print(f"reports: {json_path}, {md_path}")


if __name__ == "__main__":
    main()
