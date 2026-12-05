"""Measure BOQ cell extraction, locator and arithmetic against a local-only golden set."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any


def evaluate(
    package: dict[str, Any],
    golden: dict[str, Any],
    manifest: dict[str, Any],
) -> dict[str, tuple[int, int]]:
    inventory_by_id = {
        item["source_id"]: item for item in manifest.get("inventory", [])
    }
    expected_source = inventory_by_id.get(golden.get("source_id"))
    if expected_source is None:
        raise ValueError("Golden set source_id is not present in the source inventory")
    source_file = next((
        item for item in package.get("source_files", [])
        if item.get("file_hash") == expected_source.get("sha256")
    ), None)
    if source_file is None:
        raise ValueError("Portable Review Package does not contain the golden source file")

    evidence_by_cell = {
        (item.get("worksheet_name"), item.get("cell_ref")): item
        for item in package.get("evidence", [])
        if item.get("source_file_id") == source_file.get("source_file_id")
    }
    boq_results = {
        int(item.get("details", {}).get("row_number", -1)): item
        for item in package.get("check_results", [])
        if item.get("check_id") == "R-BOQ-01"
    }

    expected_fields = [
        (row, field, field_data)
        for row in golden.get("rows", [])
        for field, field_data in row.get("cells", {}).items()
    ]
    extraction_correct = 0
    locator_correct = 0
    formula_correct = 0
    for row, field, expected in expected_fields:
        actual = evidence_by_cell.get((golden["worksheet_name"], expected["cell_ref"]))
        if actual is None:
            continue
        expected_raw = str(expected["raw_value"])
        expected_normalized = _decimal_from_display(expected_raw)
        actual_normalized = _as_decimal(actual.get("normalized_value"))
        if actual.get("raw_value") == expected_raw and actual_normalized == expected_normalized:
            extraction_correct += 1
        if (
            actual.get("worksheet_name") == golden["worksheet_name"]
            and actual.get("cell_ref") == expected["cell_ref"]
            and str(actual.get("row_id")) == str(row["row_number"])
            and actual.get("table_id") == golden["worksheet_name"]
        ):
            locator_correct += 1
        if field == "amount" and actual.get("formula_text") == expected.get("formula_text"):
            formula_correct += 1

    arithmetic_correct = 0
    for row in golden.get("rows", []):
        result = boq_results.get(int(row["row_number"]))
        if result is None:
            continue
        try:
            quantity = _decimal_from_display(row["cells"]["quantity"]["raw_value"])
            rate = _decimal_from_display(row["cells"]["rate"]["raw_value"])
            source_amount = _decimal_from_display(row["cells"]["amount"]["raw_value"])
            places = int(row["rounding_places"])
            quantum = Decimal(1).scaleb(-places)
            expected_amount = (quantity * rate).quantize(quantum, rounding=ROUND_HALF_UP)
            recorded_calculation = _as_decimal(result.get("details", {}).get("calculated_amount"))
            recorded_amount = _as_decimal(result.get("details", {}).get("source_amount"))
        except (KeyError, TypeError, ValueError, InvalidOperation):
            continue
        if (
            result.get("outcome") == "PASS"
            and recorded_calculation == expected_amount
            and recorded_amount == source_amount.quantize(quantum, rounding=ROUND_HALF_UP)
            and expected_amount == source_amount.quantize(quantum, rounding=ROUND_HALF_UP)
            and int(result.get("details", {}).get("rounding_places", -1)) == places
        ):
            arithmetic_correct += 1

    field_total = len(expected_fields)
    row_total = len(golden.get("rows", []))
    return {
        "extraction": (extraction_correct, field_total),
        "cell_locator": (locator_correct, field_total),
        "amount_formula": (formula_correct, row_total),
        "arithmetic": (arithmetic_correct, row_total),
    }


def _decimal_from_display(value: Any) -> Decimal:
    return Decimal(str(value).replace(",", "").strip())


def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate BOQ evidence against a local-only hand-checked reference set."
    )
    parser.add_argument("review_package", type=Path)
    parser.add_argument(
        "--golden", type=Path, default=Path("tests/boq_golden_set.json"),
    )
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    args = parser.parse_args()
    if not args.golden.exists():
        parser.error(
            f"Private BOQ golden set not found at {args.golden}; it is excluded from Git by design."
        )
    try:
        package = json.loads(args.review_package.read_text(encoding="utf-8"))
        golden = json.loads(args.golden.read_text(encoding="utf-8"))
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        metrics = evaluate(package, golden, manifest)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    labels = {
        "extraction": "BOQ cell extraction",
        "cell_locator": "Worksheet/cell/row locator",
        "amount_formula": "Amount formula reference",
        "arithmetic": "Recalculated row amount",
    }
    for key, (correct, total) in metrics.items():
        print(f"{labels[key]}: {correct}/{total}")


if __name__ == "__main__":
    main()
