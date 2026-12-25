"""Generate a synthetic, engagement-scale project for the Assurance Suite.

The small synthetic demo (``generate_synthetic_demo.py``) proves the
pipeline end-to-end on a handful of rows. This generator builds a project
large enough for audit methodology to mean something:

* a three-page Main Report and Schedule B pair — 24 major bridges with
  span arrangements, 18 box culverts and 9 junctions, a declared-count
  summary and design parameters;
* a ~1,200-item cost-estimate workbook whose amounts follow Benford's
  distribution by construction (log-uniform over five whole decades);
* planted, documented anomalies an engagement team should find —
  structure-level defects, arithmetic misstatements sized against
  performance materiality, duplicate items, same-item-different-rate
  pricing and a cluster of amounts just under a ₹5 lakh approval limit;
* an ``engagement.yaml`` with materiality, sampling and forensic settings.

Every byte is generated (``SYNTHETIC-ONLY``). Output is deterministic for a
given ``--seed``. ``--run`` also executes the validation and persists the
run so the console opens straight onto it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import fitz
import yaml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from dpr_trace.money import format_inr  # noqa: E402

DEFAULT_OUTPUT = REPOSITORY_ROOT / "engagement_demo"
MARKER_NAME = "SYNTHETIC-ONLY.txt"
PROJECT_REFERENCE = "SYNTHETIC-ENGAGEMENT-DEMO"
BOQ_FILE = "Synthetic Engagement Cost Estimate.xlsx"
MAIN_FILE = "Synthetic Engagement Main Report.pdf"
SCHEDULE_FILE = "Synthetic Engagement Schedule B.pdf"
CENT = Decimal("0.01")
MILLI = Decimal("0.001")

# (description, unit, rate range in rupees) — MoRTH-style item families.
CATALOG: tuple[tuple[str, str, tuple[int, int]], ...] = (
    ("Earthwork in excavation for roadway in ordinary soil", "cum", (180, 420)),
    ("Construction of embankment with approved borrow material", "cum", (220, 520)),
    ("Granular sub-base Grade-I", "cum", (1800, 2600)),
    ("Wet mix macadam base course", "cum", (2400, 3400)),
    ("Dense bituminous macadam 50 mm", "cum", (8500, 11500)),
    ("Bituminous concrete 40 mm wearing course", "cum", (9500, 12800)),
    ("Prime coat over granular base", "sqm", (35, 60)),
    ("Tack coat over bituminous surface", "sqm", (12, 25)),
    ("PCC M15 levelling course", "cum", (5200, 6800)),
    ("RCC M30 in substructure", "cum", (8200, 10400)),
    ("RCC M35 in superstructure", "cum", (9800, 12600)),
    ("Bored cast-in-situ pile 1200 mm dia", "m", (14000, 19000)),
    ("POT-PTFE bearing 250 t capacity", "each", (85000, 140000)),
    ("Strip seal expansion joint", "m", (18000, 26000)),
    ("W-beam metal crash barrier", "m", (3200, 4600)),
    ("Thermoplastic road marking 2.5 mm", "sqm", (650, 980)),
    ("Precast cement concrete kerb", "m", (480, 720)),
    ("NP4 pipe culvert 1200 mm dia", "m", (14500, 21000)),
    ("RCC box culvert barrel", "cum", (9200, 11800)),
    ("RCC U-shaped covered drain", "m", (4200, 6400)),
    ("Turfing with sods on embankment slope", "sqm", (45, 90)),
    ("Retro-reflective overhead gantry sign", "each", (450000, 820000)),
    ("Street lighting pole 9 m with LED luminaire", "each", (38000, 56000)),
    ("Geotextile separation layer", "sqm", (110, 190)),
    ("Stone pitching on slopes", "cum", (2800, 3900)),
    ("Boulder apron for river training", "cum", (1900, 2900)),
    ("Shifting of HT electric line", "km", (1800000, 3200000)),
    ("Structural steel for toll plaza canopy", "MT", (95000, 130000)),
    ("Reinforcement steel Fe500D in foundations", "MT", (68000, 82000)),
    ("Filter media behind abutment", "cum", (1500, 2300)),
)


def _q(value: Decimal, quantum: Decimal) -> Decimal:
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


# --------------------------------------------------------------- structures


def _structures(rng: random.Random) -> dict[str, Any]:
    spans = [f"{k}x{length}" for k in (1, 2, 3, 4, 5, 6) for length in (12, 15, 18, 20, 24, 25, 30, 35, 40, 45)]
    rng.shuffle(spans)
    bridges = []
    km, metres = 11, 400
    for index in range(1, 25):
        metres += rng.randint(900, 2600)
        km, metres = km + metres // 1000, metres % 1000
        bridges.append((index, f"{km}+{metres:03d}", spans[index - 1]))
    culvert_spans = [f"{k}x{length}" for k in (1, 2, 3) for length in ("2.0", "2.5", "3.0", "3.5", "4.0", "4.5", "5.0", "6.0")]
    rng.shuffle(culvert_spans)
    culverts = []
    km, metres = 11, 150
    for index in range(1, 19):
        metres += rng.randint(1200, 3400)
        km, metres = km + metres // 1000, metres % 1000
        culverts.append((index, f"{km}+{metres:03d}", culvert_spans[index - 1]))
    junctions = []
    km, metres = 12, 0
    for index in range(1, 10):
        metres += rng.randint(3000, 7000)
        km, metres = km + metres // 1000, metres % 1000
        junctions.append((index, f"{km}+{metres:03d}", ""))

    def shift(chainage: str, delta: int) -> str:
        k, m = (int(part) for part in chainage.split("+"))
        total = k * 1000 + m + delta
        return f"{total // 1000}+{total % 1000:03d}"

    schedule_bridges = list(bridges)
    main_bridges = list(bridges)
    defects = []
    # Candidate chainage shifts on confirmed pairs (R-CH-01).
    for position, delta in ((6, 10), (14, 25)):
        seq, ch, span = schedule_bridges[position]
        schedule_bridges[position] = (seq, shift(ch, delta), span)
        defects.append({"type": "chainage_shift", "table": "major bridges", "row": seq, "delta_m": delta})
    # Span arrangement disagreement (R-ST-01 + R-CH-01 identity break).
    seq, ch, span = schedule_bridges[18]
    k, length = span.split("x")
    altered = f"{k}x{int(length) + 5}"
    schedule_bridges[18] = (seq, ch, altered)
    defects.append({"type": "span_conflict", "table": "major bridges", "row": seq, "main": span, "schedule": altered})
    # A bridge listed in Schedule B but absent from the Main Report.
    dropped = main_bridges.pop(21)
    main_bridges = [(index, ch, span) for index, (_, ch, span) in enumerate(main_bridges, start=1)]
    defects.append({"type": "absent_from_main", "table": "major bridges", "chainage": dropped[1]})

    schedule_culverts = list(culverts)
    seq, ch, span = schedule_culverts[9]
    schedule_culverts[9] = (seq, shift(ch, 5), span)
    defects.append({"type": "chainage_shift", "table": "box culverts", "row": seq, "delta_m": 5})

    main_junctions = list(junctions)
    missing_junction = main_junctions.pop(5)
    main_junctions = [(index, ch, span) for index, (_, ch, span) in enumerate(main_junctions, start=1)]
    defects.append({"type": "absent_from_main", "table": "junctions", "chainage": missing_junction[1]})

    return {
        "main": {"bridges": main_bridges, "culverts": culverts, "junctions": main_junctions},
        "schedule": {"bridges": schedule_bridges, "culverts": schedule_culverts, "junctions": junctions},
        "defects": defects,
    }


def _write_pdf(path: Path, role: str, tables: dict[str, list[tuple[int, str, str]]]) -> None:
    is_main = role == "main_report"
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    title = "Main Report" if is_main else "Schedule B — Technical Schedule"
    page.insert_text((48, 52), f"SYNTHETIC ENGAGEMENT DEMO — {title}", fontsize=14)
    page.insert_text((48, 72), "Generated test document. Not a real project. Contains no NHAI material.", fontsize=8)
    if is_main:
        page.insert_text((48, 110), "Table 6-8 Summary of structures", fontsize=11)
        rows = (("Major Bridge", 24), ("Box Culvert", 18), ("Junction", len(tables["junctions"])))
    else:
        page.insert_text((48, 110), "7.7 Abstract of structures", fontsize=11)
        rows = (("Major Bridges", 24), ("Box Culverts", 18), ("Junctions", len(tables["junctions"])))
    for offset, (label, count) in enumerate(rows):
        page.insert_text((60, 134 + offset * 18), f"{label}   {count}", fontsize=10)
    if is_main:
        page.insert_text((48, 210), "Table 6-2 Design parameters", fontsize=11)
        params = (("Design speed (km/h):", "100"), ("Carriageway width (m):", "7.0"),
                  ("Ruling gradient (%):", "3.5"))
        for offset, (label, value) in enumerate(params):
            page.insert_text((60, 234 + offset * 18), f"{label} {value}", fontsize=10)

    def table(page_obj, top: float, heading: str, end: str, structure: str,
              rows_: list[tuple[int, str, str]]) -> float:
        page_obj.insert_text((48, top), heading, fontsize=11)
        page_obj.insert_text((48, top + 20), "Sequence  Chainage  Structure  Span Arrangement", fontsize=9)
        y = top + 40
        for sequence, chainage, span in rows_:
            page_obj.insert_text((48, y), f"{sequence}  {chainage}  {structure}  {span}".rstrip(), fontsize=9)
            y += 20
        page_obj.insert_text((48, y + 4), end, fontsize=9)
        return y + 30

    prefix = "Table 6-1" if is_main else "Schedule B 7.2"
    page_two = document.new_page(width=612, height=792)
    table(page_two, 52, f"{prefix} Major Bridges", f"End of {prefix} Major Bridges", "Major Bridge", tables["bridges"])
    page_three = document.new_page(width=612, height=792)
    culvert_prefix = "Table 6-3" if is_main else "Schedule B 7.3"
    junction_prefix = "Table 6-4" if is_main else "Schedule B 7.4"
    y = table(page_three, 52, f"{culvert_prefix} Box Culverts", f"End of {culvert_prefix} Box Culverts",
              "Box Culvert", tables["culverts"])
    table(page_three, y + 10, f"{junction_prefix} Junctions", f"End of {junction_prefix} Junctions",
          "Junction", tables["junctions"])
    document.set_metadata({"title": f"Synthetic {title}", "author": "DPR Trace engagement demo"})
    document.save(path, garbage=4, deflate=True)
    document.close()


# --------------------------------------------------------------- estimate


def _item(
    rng: random.Random, target: Decimal, rates: dict[str, Decimal]
) -> tuple[str, str, Decimal, Decimal] | None:
    for _ in range(40):
        description, unit, _ = rng.choice(CATALOG)
        rate = rates[description]
        quantity = _q(target / rate, MILLI)
        if Decimal("0.5") <= quantity <= Decimal(500000):
            return description, unit, quantity, rate
    return None


def _estimate(rng: random.Random, count: int) -> dict[str, Any]:
    locations = [f"Km {k}.000–{k + 1}.500" for k in range(11, 62, 2)] + [f"MJB-{n:02d}" for n in range(1, 25)]
    # One schedule-of-rates price per item family, as in a real estimate.
    rates = {description: _q(Decimal(rng.uniform(low, high)), CENT) for description, _, (low, high) in CATALOG}
    rows: list[dict[str, Any]] = []
    while len(rows) < count:
        target = Decimal(10) ** Decimal(str(rng.uniform(2.7, 7.7)))
        picked = _item(rng, target, rates)
        if picked is None:
            continue
        description, unit, quantity, rate = picked
        rows.append({
            "description": f"{description} — {rng.choice(locations)}",
            "unit": unit, "quantity": quantity, "rate": rate,
            "amount": _q(quantity * rate, CENT), "tag": None,
        })
    planted: list[dict[str, Any]] = []

    # Same item, different rate — one reinforcement price 31% above its peers.
    steel = "Reinforcement steel Fe500D in superstructure"
    for index, rate in enumerate(("74850.00", "74850.00", "74850.00", "74850.00", "98600.00")):
        quantity = _q(Decimal(rng.uniform(18, 140)), MILLI)
        rows.insert(40 + index * 37, {
            "description": steel, "unit": "MT", "quantity": quantity, "rate": Decimal(rate),
            "amount": _q(quantity * Decimal(rate), CENT), "tag": "ssd_outlier" if index == 4 else "ssd_peer",
        })
    planted.append({"type": "same_item_different_rate", "description": steel, "outlier_rate": "98600.00",
                    "peer_rate": "74850.00"})

    # Approval-threshold avoidance — 14 slices just under ₹5,00,000.
    for slice_no in range(1, 15):
        if slice_no <= 4:
            quantity, rate = Decimal("100.000"), Decimal("4995.00")
        else:
            rate = Decimal("4850.00")
            quantity = _q(Decimal(rng.uniform(99.5, 103.0)), MILLI)
        rows.insert(300 + slice_no * 29, {
            "description": f"Bituminous patch repair — contract slice {slice_no} of 14",
            "unit": "cum", "quantity": quantity, "rate": rate,
            "amount": _q(quantity * rate, CENT), "tag": "threshold_slice",
        })
    planted.append({"type": "approval_threshold_avoidance", "threshold_inr": 500000, "items": 14})
    return {"rows": rows, "planted": planted}


def _plant_misstatements(rows: list[dict[str, Any]], performance: Decimal, rng: random.Random) -> list[dict[str, Any]]:
    """Size arithmetic and duplicate defects against performance materiality."""
    planted = []
    overstatement = _q(performance * Decimal("0.58"), Decimal(1000))
    understatement = _q(performance * Decimal("0.12"), Decimal(1000))
    candidates = [r for r in rows if r["tag"] is None and Decimal(2000000) < r["amount"] < Decimal(30000000)]
    big = candidates[3]
    under = next(r for r in rows if r["tag"] is None and r["amount"] > understatement * 3)
    big["amount"] += overstatement
    big["tag"] = "arith_over"
    planted.append({"type": "arithmetic_overstatement", "description": big["description"],
                    "misstatement_inr": str(overstatement)})
    under["amount"] -= understatement
    under["tag"] = "arith_under"
    planted.append({"type": "arithmetic_understatement", "description": under["description"],
                    "misstatement_inr": str(-understatement)})
    small = [r for r in rows if r["tag"] is None and Decimal(5000) < r["amount"] < Decimal(90000)]
    small[2]["amount"] += Decimal("12.50")
    small[2]["tag"] = "arith_trivial"
    small[9]["amount"] -= Decimal("0.40")
    small[9]["tag"] = "arith_rounding"
    planted.append({"type": "arithmetic_trivial", "misstatements_inr": ["12.50", "-0.40"]})

    # Duplicates: one material, one small (identical description, quantity, rate).
    target = performance * Decimal("0.40")
    duplicate = min(
        (r for r in rows if r["tag"] is None),
        key=lambda r: abs(r["amount"] - target),
    )
    duplicate["tag"] = "duplicate_source"
    rows.insert(rows.index(duplicate) + 211, dict(duplicate, tag="duplicate_copy"))
    small_dup = next(r for r in rows if r["tag"] is None and Decimal(40000) < r["amount"] < Decimal(200000))
    small_dup["tag"] = "duplicate_source"
    rows.insert(rows.index(small_dup) + 97, dict(small_dup, tag="duplicate_copy"))
    planted.append({"type": "duplicate_items", "amounts_inr": [str(duplicate["amount"]), str(small_dup["amount"])]})
    return planted


def _write_workbook(path: Path, rows: list[dict[str, Any]], summation_delta: Decimal) -> Decimal:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Abstract"
    sheet.append(["SYNTHETIC ENGAGEMENT DEMO — Abstract of cost (generated data)"])
    sheet.append([])
    sheet.append(["Item No", "Description", "Quantity", "Unit", "Rate", "Per", "Amount"])
    header_fill = PatternFill("solid", fgColor="0B2545")
    for cell in sheet[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    for number, row in enumerate(rows, start=1):
        sheet.append([
            f"{number}", row["description"], float(row["quantity"]), row["unit"],
            float(row["rate"]), row["unit"], float(row["amount"]),
        ])
        excel_row = sheet.max_row
        sheet.cell(excel_row, 3).number_format = "#,##0.000"
        sheet.cell(excel_row, 5).number_format = "#,##0.00"
        sheet.cell(excel_row, 7).number_format = "#,##0.00"
    total = sum((row["amount"] for row in rows), Decimal(0)) + summation_delta
    sheet.append([])
    sheet.append(["Total Rs.", None, None, None, None, None, float(total)])
    sheet.cell(sheet.max_row, 7).number_format = "#,##0.00"
    sheet.cell(sheet.max_row, 1).font = Font(bold=True)
    for column, width in (("A", 9), ("B", 70), ("C", 14), ("D", 7), ("E", 14), ("F", 7), ("G", 18)):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A4"
    workbook.save(path)
    workbook.close()
    return total


# --------------------------------------------------------------- config


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _page_count(path: Path) -> int:
    with fitz.open(path) as document:
        return document.page_count


def _scope(main_id: str, schedule_id: str, boq_id: str) -> dict[str, Any]:
    def table(table_id, role, display, structure, page, start, stop):
        return {
            "table_id": table_id, "role": role, "locator_label": display, "display_name": display,
            "structure_type": structure,
            "pages": [{"page": page, "start_after": start, "stop_before": stop,
                       "require_start": True, "require_stop": True}],
        }

    clause = {"code": "SYNTHETIC-DEMO-CODE", "version": "demo-v1"}
    return {
        "schema_version": "dpr-trace-scope-v1.0",
        "project_reference": PROJECT_REFERENCE,
        "rule_pack_version": "synthetic-engagement-pack-v1.0",
        "readability_checks": "all",
        "spec_checks": [
            {"check_id": "R-CODE-01", "label": "Design speed floor", "parameter": "design_speed",
             "role": "main_report", "page": 1, "anchor": "Design speed (km/h):", "comparator": "gte",
             "limit": [80], "unit": "km/h", "severity": "Major",
             "clause": {**clause, "section": "D-2.1", "text": "Design speed not below 80 km/h (synthetic clause)."}},
            {"check_id": "R-CODE-01", "label": "Carriageway width", "parameter": "carriageway_width",
             "role": "main_report", "page": 1, "anchor": "Carriageway width (m):", "comparator": "gte",
             "limit": [7.0], "unit": "m", "severity": "Major",
             "clause": {**clause, "section": "D-3.1", "text": "Two-lane carriageway at least 7.0 m (synthetic clause)."}},
            {"check_id": "R-CODE-01", "label": "Ruling gradient ceiling", "parameter": "ruling_gradient",
             "role": "main_report", "page": 1, "anchor": "Ruling gradient (%):", "comparator": "lte",
             "limit": [3.3], "unit": "%", "severity": "Major",
             "clause": {**clause, "section": "D-4.2", "text": "Ruling gradient not above 3.3% (synthetic clause)."}},
        ],
        "boq_check": {"source_inventory_id": boq_id, "sheet_name": "Abstract",
                      "validation_scope": "Generated engagement-scale abstract of cost"},
        "source_ids_by_role": {"main_report": main_id, "schedule_b": schedule_id},
        "tables": [
            table("main_major_bridges", "main_report", "Main Report Table 6-1 Major Bridges", "Major Bridge", 2,
                  "Table 6-1 Major Bridges", "End of Table 6-1 Major Bridges"),
            table("schedule_major_bridges", "schedule_b", "Schedule B 7.2 Major Bridges", "Major Bridge", 2,
                  "Schedule B 7.2 Major Bridges", "End of Schedule B 7.2 Major Bridges"),
            table("main_box_culverts", "main_report", "Main Report Table 6-3 Box Culverts", "Box Culvert", 3,
                  "Table 6-3 Box Culverts", "End of Table 6-3 Box Culverts"),
            table("schedule_box_culverts", "schedule_b", "Schedule B 7.3 Box Culverts", "Box Culvert", 3,
                  "Schedule B 7.3 Box Culverts", "End of Schedule B 7.3 Box Culverts"),
            table("main_junctions", "main_report", "Main Report Table 6-4 Junctions", "Junction", 3,
                  "Table 6-4 Junctions", "End of Table 6-4 Junctions"),
            table("schedule_junctions", "schedule_b", "Schedule B 7.4 Junctions", "Junction", 3,
                  "Schedule B 7.4 Junctions", "End of Schedule B 7.4 Junctions"),
        ],
        "comparisons": [
            {"group_id": "major_bridge_chainage", "left_table_id": "main_major_bridges",
             "right_table_id": "schedule_major_bridges", "rule_id": "R-CH-01",
             "label": "Major bridge chainage consistency", "span_check": True},
            {"group_id": "box_culvert_chainage", "left_table_id": "main_box_culverts",
             "right_table_id": "schedule_box_culverts", "rule_id": "R-CH-01",
             "label": "Box culvert chainage consistency"},
            {"group_id": "junction_presence", "left_table_id": "main_junctions",
             "right_table_id": "schedule_junctions", "rule_id": "R-PR-01", "check_type": "presence",
             "label": "Junction presence parity"},
        ],
        "coverage_check": {"tables": "all"},
        "declared_count_checks": [
            {"group_id": "major_bridge_counts", "label": "Major bridge declared-count consistency",
             "declared": [
                 {"count_id": "mr_major_bridge_total", "role": "main_report", "page": 1, "anchor": "Major Bridge",
                  "declared_total": 24, "display_name": "Main Report Table 6-8 Major Bridge"},
                 {"count_id": "sb_major_bridge_total", "role": "schedule_b", "page": 1, "anchor": "Major Bridges",
                  "declared_total": 24, "display_name": "Schedule B 7.7 Major Bridges"}],
             "detail_tables": ["main_major_bridges", "schedule_major_bridges"]},
            {"group_id": "box_culvert_counts", "label": "Box culvert declared-count consistency",
             "declared": [
                 {"count_id": "mr_box_culvert_total", "role": "main_report", "page": 1, "anchor": "Box Culvert",
                  "declared_total": 18, "display_name": "Main Report Table 6-8 Box Culvert"},
                 {"count_id": "sb_box_culvert_total", "role": "schedule_b", "page": 1, "anchor": "Box Culverts",
                  "declared_total": 18, "display_name": "Schedule B 7.7 Box Culverts"}],
             "detail_tables": ["main_box_culverts", "schedule_box_culverts"]},
        ],
        "coverage_only_checks": [
            {"check_id": "R-COMP-01", "rule_version": "1.0.0", "label": "Completeness checklist",
             "reason": "NO_SYNTHETIC_CHECKLIST_CONFIGURED",
             "summary": "No officer completeness checklist exists in the synthetic source set."},
        ],
    }


def _engagement() -> dict[str, Any]:
    return {
        "engagement": {
            "engagement_id": "ENG-2026-SYN-014",
            "client": "Synthetic Highway Authority — Package 3 (generated demo)",
            "engagement_type": "Machine-assisted agreed-upon procedures over a Detailed Project Report (ISRS 4400 analogue)",
            "currency": "INR",
            "team": [
                {"name": "Asha Rao", "role": "Preparer — Senior Associate"},
                {"name": "Vikram Shah", "role": "Reviewer — Manager"},
                {"name": "Meera Nair", "role": "Engagement Partner"},
            ],
        },
        "materiality": {
            "benchmark": "auto",
            "overall_pct": "2.0",
            "performance_pct": "75",
            "clearly_trivial_pct": "5",
            "rationale": "Estimate review, moderate inherent risk: 2% of the stated project cost; "
                         "PM at 75% given no prior-period misstatement history; CT at 5% of OM.",
        },
        "sampling": {"confidence": "0.90", "tolerable_misstatement": "performance_materiality",
                     "expected_misstatement_pct_of_tm": "10"},
        "forensics": {"approval_thresholds_inr": [500000, 1000000, 2500000, 10000000],
                      "threshold_band_pct": "5", "ssd_rate_deviation_pct": "15"},
    }


def _rules(boq_sheet: str) -> dict[str, dict[str, Any]]:
    rules = {}
    for name in ("r-ch-01", "r-st-01", "r-pr-01", "r-cnt-01", "r-cov-01", "r-code-01", "r-boq-02"):
        rules[name] = yaml.safe_load((REPOSITORY_ROOT / "config" / "rules" / f"{name}.yaml").read_text(encoding="utf-8"))
    boq = yaml.safe_load((REPOSITORY_ROOT / "config" / "rules" / "r-boq-01.yaml").read_text(encoding="utf-8"))
    boq["sheet_name"] = boq_sheet
    boq["headers"] = {
        "item_identifier": ["item no"], "description": ["description"], "quantity": ["quantity"],
        "quantity_unit": ["unit"], "rate": ["rate"], "rate_unit": ["per"], "amount": ["amount"],
    }
    rules["r-boq-01"] = boq
    return rules


def generate_engagement_demo(output_dir: Path, seed: int = 20261225, items: int = 1180) -> dict[str, Any]:
    output_dir = output_dir.expanduser().resolve()
    marker = output_dir / MARKER_NAME
    if output_dir.exists() and any(output_dir.iterdir()) and not marker.is_file():
        raise ValueError(f"Refusing to write into a non-empty unmarked directory: {output_dir}")
    rng = random.Random(seed)
    input_dir, data_dir, rules_dir = output_dir / "input", output_dir / "data", output_dir / "config" / "rules"
    for directory in (input_dir, data_dir, rules_dir, output_dir / ".streamlit"):
        directory.mkdir(parents=True, exist_ok=True)
    marker.write_text("Generated synthetic engagement data only. Contains no NHAI sample material.\n", encoding="utf-8")
    (output_dir / ".streamlit" / "config.toml").write_text(
        (REPOSITORY_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"), encoding="utf-8")

    structures = _structures(rng)
    main_pdf, schedule_pdf, boq_path = input_dir / MAIN_FILE, input_dir / SCHEDULE_FILE, input_dir / BOQ_FILE
    _write_pdf(main_pdf, "main_report", structures["main"])
    _write_pdf(schedule_pdf, "schedule_b", structures["schedule"])

    estimate = _estimate(rng, items)
    rows = estimate["rows"]
    engagement = _engagement()
    base_total = sum((r["amount"] for r in rows), Decimal(0))
    overall = base_total * Decimal(engagement["materiality"]["overall_pct"]) / 100
    performance = overall * Decimal(engagement["materiality"]["performance_pct"]) / 100
    planted_money = _plant_misstatements(rows, performance, rng)
    summation_delta = Decimal("1250.00")
    stated_total = _write_workbook(boq_path, rows, summation_delta)

    main_id, schedule_id, boq_id = "engagement_main_report", "engagement_schedule_b", "engagement_cost_estimate"
    manifest = {
        "schema_version": "dpr-trace-source-manifest-v1.0",
        "sources": [
            {"source_id": main_id, "role": "main_report", "file_name": main_pdf.name,
             "sha256": _sha256(main_pdf), "page_count": _page_count(main_pdf)},
            {"source_id": schedule_id, "role": "schedule_b", "file_name": schedule_pdf.name,
             "sha256": _sha256(schedule_pdf), "page_count": _page_count(schedule_pdf)},
        ],
        "inventory": [{"source_id": boq_id, "file_name": boq_path.name, "sha256": _sha256(boq_path),
                       "file_type": "xlsx", "sheet_names": ["Abstract"],
                       "available_for_optional_validation": True, "included_in_default_run": True}],
    }
    (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output_dir / "config" / "scope_manifest.yaml").write_text(
        yaml.safe_dump(_scope(main_id, schedule_id, boq_id), sort_keys=False, allow_unicode=True), encoding="utf-8")
    (output_dir / "config" / "engagement.yaml").write_text(
        yaml.safe_dump(engagement, sort_keys=False, allow_unicode=True), encoding="utf-8")
    for name, rule in _rules("Abstract").items():
        (rules_dir / f"{name}.yaml").write_text(yaml.safe_dump(rule, sort_keys=False), encoding="utf-8")

    answer_key = {
        "project_reference": PROJECT_REFERENCE,
        "seed": seed,
        "boq_items": len(rows),
        "stated_total_inr": str(stated_total),
        "summation_delta_inr": str(summation_delta),
        "structure_defects": structures["defects"],
        "estimate_anomalies": estimate["planted"] + planted_money,
        "note": "Planted anomalies the assurance suite should surface. Generated data only.",
    }
    (output_dir / "ANSWER_KEY.json").write_text(json.dumps(answer_key, indent=2) + "\n", encoding="utf-8")
    return {"root": output_dir, "answer_key": answer_key, "main": main_pdf, "schedule": schedule_pdf, "boq": boq_path}


def run_validation(root: Path) -> dict[str, Any]:
    """Validate the generated project and persist the run in its own ledger."""
    from dpr_trace.configuration import (
        load_boq_rule,
        load_validation_configuration,
        load_yaml,
        validate_boq_rule,
    )
    from dpr_trace.extractors.pdf import inspect_pdf
    from dpr_trace.provenance import source_file_from_bytes
    from dpr_trace.storage import save_validation_bundle
    from dpr_trace.validation import run_configured_validation

    rules = root / "config" / "rules"
    source_manifest, scope, rule = load_validation_configuration(
        root / "data" / "manifest.json", root / "config" / "scope_manifest.yaml", rules / "r-ch-01.yaml")
    inputs = {}
    for record in source_manifest["sources"]:
        content = (root / "input" / record["file_name"]).read_bytes()
        inputs[record["role"]] = (inspect_pdf(record["file_name"], content), content)
    boq_content = (root / "input" / BOQ_FILE).read_bytes()
    boq_rule = load_boq_rule(rules / "r-boq-01.yaml")
    validate_boq_rule(boq_rule, scope)
    bundle = run_configured_validation(
        source_inputs=inputs, source_manifest=source_manifest, scope_manifest=scope, rule_config=rule,
        boq_input=(source_file_from_bytes(BOQ_FILE, boq_content, page_count=0), boq_content),
        boq_rule_config=boq_rule, boq_integrity_rule_config=load_yaml(rules / "r-boq-02.yaml"),
        span_rule_config=load_yaml(rules / "r-st-01.yaml"), coverage_rule_config=load_yaml(rules / "r-cov-01.yaml"),
        presence_rule_config=load_yaml(rules / "r-pr-01.yaml"), count_rule_config=load_yaml(rules / "r-cnt-01.yaml"),
        spec_rule_config=load_yaml(rules / "r-code-01.yaml"),
    )
    database = root / ".dpr_trace" / "dpr_trace.sqlite"
    save_validation_bundle(database, bundle)
    counts = {"PASS": 0, "FINDING": 0, "NOT_ASSESSED": 0}
    for result in bundle.results:
        counts[result.outcome.value] += 1
    return {"run_id": bundle.run.run_id, "counts": counts, "findings": len(bundle.findings),
            "evidence": len(bundle.evidence), "seconds": bundle.run.profile.get("total_seconds"),
            "database": database}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--items", type=int, default=1180, help="base BOQ items before planted rows")
    parser.add_argument("--run", action="store_true", help="also validate and persist the run")
    args = parser.parse_args()
    try:
        paths = generate_engagement_demo(args.output_dir, seed=args.seed, items=args.items)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    key = paths["answer_key"]
    print(f"Engagement demo created: {paths['root']}")
    stated = Decimal(str(key["stated_total_inr"]))
    print(f"  BOQ items: {key['boq_items']} · stated total {format_inr(int(stated * 100))}")
    print(f"  planted: {len(key['structure_defects'])} structure defects, {len(key['estimate_anomalies'])} estimate anomalies")
    if args.run:
        outcome = run_validation(paths["root"])
        counts = " | ".join(f"{k}={v}" for k, v in outcome["counts"].items())
        print(f"  run {outcome['run_id']}: {counts} · {outcome['findings']} findings · "
              f"{outcome['evidence']} evidence · {outcome['seconds']}s")
    print(f"Launch: cd {paths['root']} && PYTHONPATH={REPOSITORY_ROOT / 'src'} uvicorn dpr_trace.server:app --port 8000")


if __name__ == "__main__":
    main()
