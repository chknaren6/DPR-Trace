"""Excel audit workpaper file — the engagement team's working document.

One workbook per run, laid out the way an audit team works: a cover with
the content seal, a lead schedule with section sign-offs, the issue
register, materiality and the summary of differences, the monetary-unit
sample with blank vouching columns, forensic analytics, an evidence index
and the full hash-chained ledger. Amounts use Indian lakh/crore digit
grouping; every number comes from ``build_assurance`` — nothing is typed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

NAVY = "0B2545"
BRASS = "C9A227"
INR_FORMAT = '[>=10000000]##\\,##\\,##\\,##0.00;[>=100000]##\\,##\\,##0.00;##,##0.00'
THIN = Side(style="thin", color="C9CED6")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", fgColor=NAVY)
BAND_FILL = PatternFill("solid", fgColor="F3F5F8")
RAG_FILL = {
    "red": PatternFill("solid", fgColor="F4CCCC"),
    "amber": PatternFill("solid", fgColor="FCE8B2"),
    "green": PatternFill("solid", fgColor="D9EAD3"),
    "grey": PatternFill("solid", fgColor="E7E9EC"),
}
TICKMARKS = (
    ("R", "Recalculated by DPR Trace (R-BOQ-01) — quantity × rate agreed to amount"),
    ("✓", "Agreed to cited source evidence without exception"),
    ("✗", "Exception noted — see summary of differences"),
    ("Σ", "Footed / cross-footed (R-BOQ-02)"),
    ("S", "Selected in the monetary-unit sample (ISA 530)"),
    ("V", "Vouched to measurement book / schedule of rates by the engagement team"),
    ("⚑", "Forensic indicator — targeted procedure required"),
    ("⛓", "Recorded in the hash-chained governance ledger"),
)


def _rupees(paise: int | None) -> float | None:
    return None if paise is None else int(paise) / 100


def _header(sheet, row: int, headers: list[str]) -> None:
    for column, title in enumerate(headers, start=1):
        cell = sheet.cell(row=row, column=column, value=title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = BORDER


def _rows(sheet, start: int, rows: list[list[Any]], money_columns: tuple[int, ...] = ()) -> int:
    for offset, values in enumerate(rows):
        row = start + offset
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row, column=column, value=value)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=isinstance(value, str) and len(value) > 30)
            if column in money_columns and isinstance(value, (int, float)):
                cell.number_format = INR_FORMAT
            if offset % 2:
                cell.fill = BAND_FILL
    return start + len(rows)


def _widths(sheet, widths: list[int]) -> None:
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width


def _title(sheet, text: str, subtitle: str | None = None) -> int:
    sheet["A1"] = text
    sheet["A1"].font = Font(bold=True, size=14, color=NAVY)
    if subtitle:
        sheet["A2"] = subtitle
        sheet["A2"].font = Font(italic=True, size=9, color="5B6573")
    return 4


def _kv(sheet, start: int, pairs: list[tuple[str, Any]], money_keys: tuple[str, ...] = ()) -> int:
    for offset, (key, value) in enumerate(pairs):
        label = sheet.cell(row=start + offset, column=1, value=key)
        label.font = Font(bold=True, color=NAVY)
        label.border = BORDER
        cell = sheet.cell(row=start + offset, column=2, value=value)
        cell.border = BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if key in money_keys and isinstance(value, (int, float)):
            cell.number_format = INR_FORMAT
    return start + len(pairs)


def build_workpaper(assurance: dict[str, Any], package: dict[str, Any], events: list[dict[str, Any]]) -> bytes:
    workbook = Workbook()
    _cover(workbook.active, assurance, package)
    _lead(workbook.create_sheet("Lead"), assurance)
    _issues(workbook.create_sheet("Issues"), assurance)
    _materiality(workbook.create_sheet("Materiality & SAD"), assurance)
    _sampling(workbook.create_sheet("MUS sample"), assurance)
    _forensics(workbook.create_sheet("Forensics"), assurance)
    _assertions(workbook.create_sheet("Assertions"), assurance)
    _evidence(workbook.create_sheet("Evidence index"), package)
    _ledger(workbook.create_sheet("Ledger"), events, assurance)
    _tickmarks(workbook.create_sheet("Tickmarks"))
    for sheet in workbook.worksheets:
        sheet.sheet_view.showGridLines = False
        sheet.page_setup.orientation = "landscape"
        sheet.oddFooter.left.text = "DPR Trace — machine-assisted workpaper · factual findings, no opinion"
        sheet.oddFooter.right.text = "&P / &N"
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _cover(sheet, assurance, package) -> None:
    sheet.title = "Cover"
    engagement = assurance["engagement"]
    row = _title(sheet, "Audit workpaper file — DPR Trace Assurance Suite",
                 "PRIVATE AND CONFIDENTIAL · machine-assisted factual findings · no assurance opinion is expressed")
    state = assurance["state"]
    row = _kv(sheet, row, [
        ("Engagement", engagement.get("engagement_id")),
        ("Client / project", engagement.get("client")),
        ("Engagement type", engagement.get("engagement_type")),
        ("Run", package["run"]["run_id"]),
        ("Run timestamp (UTC)", package["run"]["timestamp"]),
        ("Rule pack / severity policy", f"{package['run']['rule_pack_version']} / {package['run']['severity_policy_version']}"),
        ("File status", state["status"].replace("_", " ")),
        ("Overall RAG", assurance["overall_level"].upper()),
        ("Headline", assurance["headline"]),
        ("Content seal (Merkle root)", assurance["seal"]["root"]),
        ("Seal algorithm / leaves", f"{assurance['seal']['algorithm']} / {assurance['seal']['leaf_count']}"),
        ("Ledger head", assurance["chain"]["head"]),
        ("Ledger verification", "VERIFIED" if assurance["chain"]["ok"] else f"BROKEN — {assurance['chain']['reason']}"),
        ("Methodology parameters", engagement.get("config_source")),
        ("Generated (UTC)", datetime.now(UTC).isoformat(timespec="seconds")),
    ])
    row += 1
    sheet.cell(row=row, column=1, value="Dashboard").font = Font(bold=True, size=12, color=NAVY)
    row += 1
    _header(sheet, row, ["Area", "Status", "Figure", "Detail"])
    for offset, tile in enumerate(assurance["tiles"], start=1):
        values = [tile["title"], tile["level"].upper(), tile["value"], tile["detail"]]
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row + offset, column=column, value=value)
            cell.border = BORDER
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.cell(row=row + offset, column=2).fill = RAG_FILL[tile["level"]]
    team = engagement.get("team") or []
    if team:
        row += len(assurance["tiles"]) + 2
        sheet.cell(row=row, column=1, value="Engagement team").font = Font(bold=True, size=12, color=NAVY)
        _header(sheet, row + 1, ["Name", "Role"])
        _rows(sheet, row + 2, [[m.get("name"), m.get("role")] for m in team])
    _widths(sheet, [30, 70, 30, 70])


def _lead(sheet, assurance) -> None:
    row = _title(sheet, "Lead schedule — procedures, results and sign-off",
                 "One row per workpaper section; sign-offs replayed from the hash-chained ledger")
    by_rule = assurance["stats"]["checks_by_rule"]
    _header(sheet, row, ["WP ref", "Section", "Standard", "Rules", "PASS", "FINDING", "NOT ASSESSED",
                         "Preparer", "Prepared (UTC)", "Reviewer", "Reviewed (UTC)", "Open notes"])
    rows = []
    for section in assurance["state"]["sections"]:
        totals = {"PASS": 0, "FINDING": 0, "NOT_ASSESSED": 0}
        for rule in section["rules"]:
            for outcome, count in (by_rule.get(rule) or {}).items():
                totals[outcome] = totals.get(outcome, 0) + count
        prep, rev = section["preparer"] or {}, section["reviewer"] or {}
        rows.append([
            section["wp_ref"], section["title"], section.get("standard"), ", ".join(section["rules"]) or "assurance",
            totals["PASS"], totals["FINDING"], totals["NOT_ASSESSED"],
            prep.get("actor"), (prep.get("timestamp") or "")[:19], rev.get("actor"), (rev.get("timestamp") or "")[:19],
            section["open_notes"],
        ])
    end = _rows(sheet, row + 1, rows)
    partner = assurance["state"].get("partner")
    sheet.cell(row=end + 1, column=1, value="Engagement partner sign-off").font = Font(bold=True, color=NAVY)
    sheet.cell(row=end + 1, column=2, value=(
        f"{partner['actor']} — {partner['timestamp'][:19]} UTC — file archived" if partner else "Not yet signed"))
    _widths(sheet, [8, 34, 34, 26, 8, 9, 13, 18, 20, 18, 20, 11])
    sheet.freeze_panes = sheet.cell(row=row + 1, column=3)


def _issues(sheet, assurance) -> None:
    register = assurance["register"]
    row = _title(sheet, "Issue register — risk-rated observations", register["matrix_rule"])
    _header(sheet, row, ["Ref", "Rating", "WP", "Rule", "Observation", "Assertions", "Impact", "Pervasiveness",
                         "Amount (₹)", "Recommendation", "Disposition", "Management response", "Owner",
                         "Target date", "Finding ID"])
    rows = []
    for issue in register["issues"]:
        response = issue.get("management_response") or {}
        rows.append([
            issue["ref"], issue["rating"], issue["wp_ref"], issue["rule_id"], issue["title"],
            ", ".join(issue["assertions"]), issue["impact_label"], issue["pervasiveness_label"],
            _rupees(issue["amount_paise"]), issue["recommendation"], issue["review_status"],
            response.get("response"), response.get("owner"), response.get("target_date"), issue["finding_id"],
        ])
    _rows(sheet, row + 1, rows, money_columns=(9,))
    for offset, issue in enumerate(register["issues"], start=1):
        level = {"High": "red", "Medium": "amber", "Low": "green"}[issue["rating"]]
        sheet.cell(row=row + offset, column=2).fill = RAG_FILL[level]
    _widths(sheet, [8, 9, 7, 10, 60, 24, 12, 13, 16, 60, 24, 40, 16, 12, 38])
    sheet.freeze_panes = sheet.cell(row=row + 1, column=3)


def _materiality(sheet, assurance) -> None:
    materiality, sad = assurance["materiality"], assurance["sad"]
    row = _title(sheet, "Materiality (ISA 320) and summary of audit differences (ISA 450)",
                 "Indicator only — whether the estimate is materially misstated is the partner's judgement")
    if materiality.get("status") != "COMPUTED":
        sheet.cell(row=row, column=1, value=materiality.get("reason"))
        return
    row = _kv(sheet, row, [
        ("Benchmark", materiality["benchmark"]["label"]),
        ("Benchmark amount (₹)", _rupees(materiality["benchmark"]["paise"])),
        (f"Overall materiality — {materiality['overall_pct']}% (₹)", _rupees(materiality["overall_paise"])),
        (f"Performance materiality — {materiality['performance_pct']}% of OM (₹)", _rupees(materiality["performance_paise"])),
        (f"Clearly trivial — {materiality['clearly_trivial_pct']}% of OM (₹)", _rupees(materiality["clearly_trivial_paise"])),
        ("Rationale", materiality.get("rationale")),
    ], money_keys=(
        "Benchmark amount (₹)",
        f"Overall materiality — {materiality['overall_pct']}% (₹)",
        f"Performance materiality — {materiality['performance_pct']}% of OM (₹)",
        f"Clearly trivial — {materiality['clearly_trivial_pct']}% of OM (₹)",
    ))
    row += 1
    _header(sheet, row, ["Ref", "Type", "Source", "Description", "Location", "Overstatement (₹)",
                         "Understatement (₹)", "Clearly trivial", "Finding ID"])
    rows = [[
        r["ref"], r["type"], r["source"], r["description"], r["location"],
        _rupees(r["amount_paise"]) if r["amount_paise"] > 0 else None,
        _rupees(-r["amount_paise"]) if r["amount_paise"] < 0 else None,
        "Yes — not accumulated" if r["clearly_trivial"] else "No", r.get("finding_id"),
    ] for r in sad["rows"]]
    end = _rows(sheet, row + 1, rows, money_columns=(6, 7))
    end = _kv(sheet, end + 1, [
        ("Accumulated overstatement (₹)", _rupees(sad["overstatement_paise"])),
        ("Accumulated understatement (₹)", _rupees(sad["understatement_paise"])),
        ("Gross accumulated (₹)", _rupees(sad["gross_paise"])),
        ("Utilisation of performance materiality", f"{sad['utilisation_of_pm_pct']}%"),
        ("Indicator", sad["indicator"].replace("_", " ")),
        ("Narrative", sad["narrative"]),
        ("Qualitative considerations", f"{sad['qualitative']['count']} non-monetary finding(s) — {sad['qualitative']['note']}"),
        ("Comparison basis", sad["comparison_basis"]),
    ], money_keys=("Accumulated overstatement (₹)", "Accumulated understatement (₹)", "Gross accumulated (₹)"))
    _widths(sheet, [44, 60, 34, 50, 26, 18, 18, 20, 38])


def _sampling(sheet, assurance) -> None:
    plan, evaluation = assurance["sampling"]["plan"], assurance["sampling"]["evaluation"]
    row = _title(sheet, "Monetary-unit sample (ISA 530)",
                 "Re-performable: the same run and parameters always reproduce this selection")
    if plan.get("status") != "PLANNED":
        sheet.cell(row=row, column=1, value=plan.get("reason"))
        return
    row = _kv(sheet, row, [
        ("Population book value (₹)", _rupees(plan["book_value_paise"])),
        ("Population items", plan["population_items"]),
        ("Confidence", plan["confidence"]),
        ("Reliability factor (Poisson, 0 errors)", plan["reliability_factor"]),
        ("Tolerable misstatement (₹)", _rupees(plan["tolerable_paise"])),
        ("Expected misstatement (₹)", _rupees(plan["expected_paise"])),
        ("Expansion factor", plan["expansion_factor"]),
        ("Planned sample size", plan["planned_sample_size"]),
        ("Distinct items selected / top stratum", f"{plan['selected_items']} / {plan['top_stratum_items']}"),
        ("Sampling interval (₹)", _rupees(plan["interval_paise"])),
        ("Random start (paise) / seed hash", f"{plan['random_start_paise'] if plan['random_start_paise'] is not None else 'n/a (100% examination)'} / {plan['seed_hash']}"),
        ("Coverage of book value", f"{plan['coverage_pct']}%"),
        ("Method", plan["method"]),
        ("Evaluation", evaluation.get("narrative")),
    ], money_keys=("Population book value (₹)", "Tolerable misstatement (₹)", "Expected misstatement (₹)",
                   "Sampling interval (₹)"))
    row += 1
    _header(sheet, row, ["Sample", "Tick", "Row", "Description", "Book (₹)", "Recalculated (₹)", "Top stratum",
                         "Vouched (₹)", "Valuation diff (₹)", "Tainting", "Status", "Vouched to (document)",
                         "Initials"])
    evaluated = {r["result_id"]: r for r in evaluation.get("rows", [])}
    rows = []
    for item in plan["sample"]:
        result = evaluated.get(item["result_id"], {})
        tick = "S V ✗" if result.get("status") == "VOUCHED_EXCEPTION" else (
            "S V ✓" if result.get("status") == "VOUCHED_NO_EXCEPTION" else "S")
        rows.append([
            item["sample_ref"], tick, item["row_number"], item["description"], _rupees(item["book_paise"]),
            _rupees(item["arithmetic_paise"]), "Yes" if item["top_stratum"] else "", _rupees(result.get("vouched_paise")),
            _rupees(result.get("valuation_misstatement_paise")), result.get("tainting"),
            (result.get("status") or "PENDING_VOUCHING").replace("_", " "), None, None,
        ])
    _rows(sheet, row + 1, rows, money_columns=(5, 6, 8, 9))
    _widths(sheet, [44, 8, 7, 60, 18, 18, 11, 18, 18, 10, 22, 26, 9])
    sheet.freeze_panes = sheet.cell(row=row + 1, column=4)


def _forensics(sheet, assurance) -> None:
    forensics = assurance["forensics"]
    row = _title(sheet, "Forensic data analytics (ISA 240 / ISA 520)", forensics.get("disclaimer"))
    if forensics.get("status") != "TESTED":
        sheet.cell(row=row, column=1, value=forensics.get("reason"))
        return
    _header(sheet, row, ["Indicator", "Level", "Result"])
    for offset, indicator in enumerate(forensics["indicators"], start=1):
        for column, value in enumerate((indicator["test"], indicator["level"].upper(), indicator["text"]), start=1):
            cell = sheet.cell(row=row + offset, column=column, value=value)
            cell.border = BORDER
        sheet.cell(row=row + offset, column=2).fill = RAG_FILL[indicator["level"]]
    row += len(forensics["indicators"]) + 2
    for key in ("benford_first_digit", "benford_first_two"):
        test = forensics[key]
        sheet.cell(row=row, column=1, value=f"Benford — {test['test']} (n={test['n']})").font = Font(bold=True, color=NAVY)
        if test["status"] != "TESTED":
            sheet.cell(row=row + 1, column=1, value=test.get("reason"))
            row += 3
            continue
        sheet.cell(row=row + 1, column=1, value=(
            f"MAD {test['mad']} · expected {test['expected_mad']} · excess {test['excess_mad']} → {test['conformity']} · "
            f"χ² {test['chi_square']} (df {test['dof']}, p={test['p_value']})"))
        _header(sheet, row + 2, ["Digit(s)", "Observed", "Observed %", "Expected %", "z", "Significant"])
        end = _rows(sheet, row + 3, [[r["digit"], r["observed"], r["observed_pct"], r["expected_pct"], r["z"],
                                      "Yes" if r["significant"] else ""] for r in test["rows"]])
        row = end + 2
    sheet.cell(row=row, column=1, value="Approval-threshold avoidance").font = Font(bold=True, color=NAVY)
    _header(sheet, row + 1, ["Threshold", "Band below", "Just below", "Band above", "Just above", "p-value", "Status"])
    end = _rows(sheet, row + 2, [[t["threshold_inr"], t["below_band"], t["just_below"], t["above_band"],
                                  t["just_above"], t["p_value"], t["status"]] for t in forensics["threshold_avoidance"]])
    row = end + 2
    sheet.cell(row=row, column=1, value="Same item, different rate").font = Font(bold=True, color=NAVY)
    _header(sheet, row + 1, ["Description", "Unit", "Items", "Median rate", "Spread %", "Row", "Cell", "Rate", "Deviation %", "Outlier"])
    lines = []
    for group in forensics["same_same_different"]:
        for member in group["rows"]:
            lines.append([group["description"], group["unit"], group["items"], group["median_rate"], group["spread_pct"],
                          member["row_number"], member["cell"], member["rate"], member["deviation_pct"],
                          "⚑" if member["outlier"] else ""])
    _rows(sheet, row + 2, lines)
    _widths(sheet, [34, 26, 12, 26, 12, 10, 18, 14, 12, 9])


def _assertions(sheet, assurance) -> None:
    matrix = assurance["assertions"]
    row = _title(sheet, "Assertion coverage matrix", "Which procedures give evidence for which assertion")
    _header(sheet, row, ["Assertion", "Description", "Rules run", "Procedures", "PASS", "FINDING", "NOT ASSESSED", "Status"])
    _rows(sheet, row + 1, [[r["assertion"], r["description"], ", ".join(r["rules_run"]), ", ".join(r["procedures"]),
                            r["pass"], r["finding"], r["not_assessed"], r["status"].replace("_", " ")]
                           for r in matrix["rows"]])
    _widths(sheet, [24, 54, 34, 44, 8, 9, 13, 16])


def _evidence(sheet, package) -> None:
    row = _title(sheet, "Evidence index", "Every cited record in the run — page/table/row or worksheet!cell")
    sources = {s["source_file_id"]: s["file_name"] for s in package["source_files"]}
    _header(sheet, row, ["Evidence ID", "Source", "Location", "Locator", "Raw value", "Normalized", "Unit", "Quality", "Evidence hash"])
    rows = []
    for item in package["evidence"]:
        location = (f"{item['worksheet_name']}!{item['cell_ref']}" if item.get("worksheet_name")
                    else f"p.{item['page']} · {item.get('table_id') or ''} row {item.get('row_id') or ''}")
        rows.append([item["evidence_id"], sources.get(item["source_file_id"], item["source_file_id"]), location,
                     item["locator"], item["raw_value"], str(item.get("normalized_value")), item.get("unit"),
                     item["extraction_quality"], item["evidence_hash"]])
    _rows(sheet, row + 1, rows)
    _widths(sheet, [40, 36, 26, 44, 20, 18, 8, 9, 66])
    sheet.freeze_panes = sheet.cell(row=row + 1, column=2)


def _ledger(sheet, events, assurance) -> None:
    chain = assurance["chain"]
    row = _title(sheet, "Governance ledger (hash-chained, append-only)",
                 f"Genesis {chain['genesis']} anchored to content seal {assurance['seal']['root']} · "
                 + ("VERIFIED" if chain["ok"] else f"BROKEN — {chain['reason']}"))
    _header(sheet, row, ["Seq", "Timestamp (UTC)", "Event", "Subject", "Actor", "Role", "Payload", "Prev hash", "Entry hash"])
    import json

    _rows(sheet, row + 1, [[e["seq"], e["timestamp"][:19], e["event_type"], e["subject"], e["actor"], e.get("role"),
                            json.dumps(e["payload"], ensure_ascii=False), e["prev_hash"], e["entry_hash"]]
                           for e in events])
    _widths(sheet, [6, 20, 16, 38, 18, 12, 60, 66, 66])


def _tickmarks(sheet) -> None:
    row = _title(sheet, "Tick-mark legend")
    _header(sheet, row, ["Mark", "Meaning"])
    _rows(sheet, row + 1, [list(item) for item in TICKMARKS])
    _widths(sheet, [8, 90])
