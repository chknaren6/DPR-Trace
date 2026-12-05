"""Generate a self-contained synthetic project for the DPR Trace workbench."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import fitz
from openpyxl import Workbook
import yaml


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPOSITORY_ROOT / "synthetic_demo"
MARKER_NAME = "SYNTHETIC-ONLY.txt"


def generate_synthetic_demo(output_dir: Path) -> dict[str, Path]:
    """Write only generated PDFs, a workbook and the matching project config."""
    output_dir = output_dir.expanduser().resolve()
    marker = output_dir / MARKER_NAME
    if output_dir.exists() and any(output_dir.iterdir()) and not marker.is_file():
        raise ValueError(
            f"Refusing to write into a non-empty unmarked directory: {output_dir}"
        )

    input_dir = output_dir / "input"
    data_dir = output_dir / "data"
    rules_dir = output_dir / "config" / "rules"
    streamlit_dir = output_dir / ".streamlit"
    for directory in (input_dir, data_dir, rules_dir, streamlit_dir):
        directory.mkdir(parents=True, exist_ok=True)
    (streamlit_dir / "config.toml").write_text(
        (REPOSITORY_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    marker.write_text(
        "Generated synthetic validation data only. Contains no NHAI sample material.\n",
        encoding="utf-8",
    )

    main_report = input_dir / "Synthetic Main Report.pdf"
    schedule = input_dir / "Synthetic Technical Schedule.pdf"
    boq = input_dir / "Synthetic Cost Estimate.xlsx"
    _write_schedule(
        main_report,
        "Synthetic Main Report Table",
        (
            (1, "12+000", "9x30"),
            (2, "13+100", "1x12"),
            (3, "14+200", "1x12"),
        ),
    )
    _write_schedule(
        schedule,
        "Synthetic Technical Schedule Table",
        (
            (1, "12+000", "9x30"),
            (2, "13+105", "1x12"),
            (3, "14+200", "1x12"),
        ),
    )
    _write_boq(boq)

    main_id = "synthetic_main_report"
    schedule_id = "synthetic_technical_schedule"
    boq_id = "synthetic_cost_estimate"
    source_manifest = {
        "schema_version": "dpr-trace-source-manifest-v1.0",
        "sources": [
            _source_record(main_id, "main_report", main_report),
            _source_record(schedule_id, "schedule_b", schedule),
        ],
        "inventory": [{
            "source_id": boq_id,
            "file_name": boq.name,
            "sha256": _sha256(boq),
            "file_type": "xlsx",
            "sheet_names": ["Abstract"],
            "available_for_optional_validation": True,
            "included_in_default_run": False,
        }],
    }
    scope_manifest = {
        "schema_version": "dpr-trace-scope-v1.0",
        "project_reference": "SYNTHETIC-DEMO-ONLY",
        "rule_pack_version": "synthetic-demo-pack-v1.0",
        "boq_check": {
            "source_inventory_id": boq_id,
            "sheet_name": "Abstract",
            "validation_scope": "Generated two-row arithmetic example only",
        },
        "source_ids_by_role": {
            "main_report": main_id,
            "schedule_b": schedule_id,
        },
        "tables": [
            {
                "table_id": "synthetic_main_structures",
                "role": "main_report",
                "locator_label": "Synthetic Main Report table",
                "display_name": "Synthetic Main Report structures",
                "structure_type": "Synthetic Structure",
                "pages": [{
                    "page": 1,
                    "start_after": "Synthetic Main Report Table",
                    "stop_before": "End Synthetic Main Report Table",
                    "require_start": True,
                    "require_stop": True,
                }],
            },
            {
                "table_id": "synthetic_schedule_structures",
                "role": "schedule_b",
                "locator_label": "Synthetic Technical Schedule table",
                "display_name": "Synthetic Technical Schedule structures",
                "structure_type": "Synthetic Structure",
                "pages": [{
                    "page": 1,
                    "start_after": "Synthetic Technical Schedule Table",
                    "stop_before": "End Synthetic Technical Schedule Table",
                    "require_start": True,
                    "require_stop": True,
                }],
            },
        ],
        "comparisons": [{
            "group_id": "synthetic_structure_chainage",
            "left_table_id": "synthetic_main_structures",
            "right_table_id": "synthetic_schedule_structures",
            "rule_id": "R-CH-01",
            "label": "Synthetic cross-document chainage comparison",
        }],
        "coverage_only_checks": [
            {
                "check_id": "R-COMP-01",
                "rule_version": "1.0.0",
                "label": "Completeness",
                "reason": "NO_SYNTHETIC_CHECKLIST_CONFIGURED",
                "summary": "No synthetic completeness checklist is configured.",
            },
            {
                "check_id": "R-CODE-01",
                "rule_version": "1.0.0",
                "label": "Code compliance",
                "reason": "NO_SYNTHETIC_CLAUSE_REFERENCE_CONFIGURED",
                "summary": "No code clause text or version is configured in this synthetic demo.",
                "verdict_status": "ABSTAINED",
            },
        ],
    }
    chainage_rule = {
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
    boq_rule = {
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
    _write_json(data_dir / "manifest.json", source_manifest)
    _write_yaml(output_dir / "config" / "scope_manifest.yaml", scope_manifest)
    _write_yaml(rules_dir / "r-ch-01.yaml", chainage_rule)
    _write_yaml(rules_dir / "r-boq-01.yaml", boq_rule)
    integrity_rule = {
        "rule_id": "R-BOQ-02",
        "version": "1.0.0",
        "severity_policy_version": "severity-policy-prototype-v1.0",
        "stated_total_labels": ["total rs.", "total", "grand total"],
    }
    _write_yaml(rules_dir / "r-boq-02.yaml", integrity_rule)

    return {
        "root": output_dir,
        "main_report": main_report,
        "schedule": schedule,
        "boq": boq,
        "manifest": data_dir / "manifest.json",
        "scope": output_dir / "config" / "scope_manifest.yaml",
        "chainage_rule": rules_dir / "r-ch-01.yaml",
        "boq_rule": rules_dir / "r-boq-01.yaml",
    }


def _write_schedule(
    path: Path,
    title: str,
    rows: tuple[tuple[int, str, str], ...],
) -> None:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((48, 48), title, fontsize=14)
    page.insert_text((48, 82), "Sequence  Chainage  Structure  Span Arrangement", fontsize=10)
    for index, (sequence, chainage, arrangement) in enumerate(rows):
        y = 112 + (index * 28)
        page.insert_text(
            (48, y),
            f"{sequence}  {chainage}  Synthetic Structure  {arrangement}",
            fontsize=10,
        )
    page.insert_text((48, 220), f"End {title}", fontsize=10)
    document.set_metadata({"title": title, "author": "DPR Trace Synthetic Demo"})
    document.save(path, garbage=4, deflate=True)
    document.close()


def _write_boq(path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Abstract"
    sheet.append(["Item No", "Description", "Quantity", "Unit", "Rate", "Per", "Amount"])
    sheet.append([1, "Synthetic passing item", 2.5, "m", 1000, "INR/m", 2500])
    sheet.append([2, "Synthetic amount mismatch", 4, "m", 1200, "INR/m", 4900])
    sheet.append(["Total Rs.", None, None, None, None, None, 7405])
    for row_number in (2, 3, 4):
        sheet.cell(row_number, 3).number_format = "0.00"
        sheet.cell(row_number, 5).number_format = "#,##0.00"
        sheet.cell(row_number, 7).number_format = "#,##0.00"
    sheet.column_dimensions["B"].width = 34
    sheet.column_dimensions["C"].width = 14
    sheet.column_dimensions["E"].width = 14
    sheet.column_dimensions["G"].width = 16
    workbook.save(path)
    workbook.close()


def _source_record(source_id: str, role: str, path: Path) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "role": role,
        "file_name": path.name,
        "sha256": _sha256(path),
        "page_count": 1,
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _write_yaml(path: Path, data: dict[str, Any]) -> None:
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create generated PDFs, an XLSX and config for a synthetic-only DPR Trace demo."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output directory (default: synthetic_demo/ in the repository)",
    )
    args = parser.parse_args()
    try:
        paths = generate_synthetic_demo(args.output_dir)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Synthetic demo created: {paths['root']}")
    print("Generated files: two one-page PDFs and one two-row workbook")
    print("Launch: cd <output-dir> && streamlit run <repo>/src/dpr_trace/app.py")


if __name__ == "__main__":
    main()
