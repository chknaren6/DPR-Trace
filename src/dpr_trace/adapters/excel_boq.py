"""Header-driven extraction of workbook quantity/rate/amount rows."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from dpr_trace.models import Evidence, ExtractionQuality, SourceFile
from dpr_trace.provenance import sha256_bytes


@dataclass(frozen=True)
class BoqRow:
    row_number: int
    item_identifier: str | None
    description: str
    quantity: Decimal | None
    rate: Decimal | None
    amount: Decimal | None
    rounding_places: int | None
    evidence: tuple[Evidence, ...]
    extraction_issues: tuple[str, ...]


@dataclass(frozen=True)
class BoqExtraction:
    sheet_name: str
    header_row: int | None
    rows: tuple[BoqRow, ...]
    warnings: tuple[str, ...]


def extract_boq_rows(
    source_file: SourceFile,
    content: bytes,
    rule_config: dict[str, Any],
) -> BoqExtraction:
    """Extract one configured worksheet; headers and cell locations are discovered."""
    if source_file.file_hash != sha256_bytes(content):
        raise ValueError("SOURCE_VERSION_HASH_MISMATCH")
    if source_file.source_file_id != f"sf_{source_file.file_hash}":
        raise ValueError("SOURCE_FILE_ID_MISMATCH")

    sheet_name = str(rule_config["sheet_name"])
    # read_only streams only the iterated worksheet — a full parse of a real
    # NHAI workbook (70+ sheets) costs seconds per open otherwise.
    formulas = load_workbook(BytesIO(content), read_only=True, data_only=False)
    values = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        if sheet_name not in formulas.sheetnames or sheet_name not in values.sheetnames:
            return BoqExtraction(sheet_name, None, (), ("WORKSHEET_NOT_FOUND",))
        formula_sheet = formulas[sheet_name]
        value_sheet = values[sheet_name]
        columns, header_row = _find_header_columns(
            value_sheet,
            rule_config.get("headers", {}),
            int(rule_config.get("header_scan_rows", 20)),
        )
        if header_row is None:
            return BoqExtraction(sheet_name, None, (), ("REQUIRED_HEADERS_NOT_FOUND",))

        # One streaming pass over the formula sheet — read-only worksheets do
        # not support random .cell() access.
        formula_rows = {
            row_number: row
            for row_number, row in enumerate(
                formula_sheet.iter_rows(min_row=header_row + 1),
                start=header_row + 1,
            )
        }

        def _fcell(row_number: int, column: int | None) -> Any:
            row = formula_rows.get(row_number)
            if row is None or column is None or column >= len(row):
                return None
            return row[column]

        rows = []
        for row_number, value_row in enumerate(
            value_sheet.iter_rows(min_row=header_row + 1, values_only=True),
            start=header_row + 1,
        ):
            description_value = _value_at(value_row, columns["description"])
            quantity_value = _value_at(value_row, columns["quantity"])
            rate_value = _value_at(value_row, columns["rate"])
            amount_value = _value_at(value_row, columns["amount"])
            if description_value is None or not str(description_value).strip():
                continue
            if quantity_value is None and rate_value is None and amount_value is None:
                continue

            item_value = _value_at(value_row, columns.get("item_identifier"))
            item_identifier = _display_value(item_value, "General") if item_value is not None else None
            description = str(description_value).strip()
            quantity_cell = _fcell(row_number, columns["quantity"])
            rate_cell = _fcell(row_number, columns["rate"])
            amount_cell = _fcell(row_number, columns["amount"])
            q_unit_value = _value_at(value_row, columns.get("quantity_unit"))
            r_unit_value = _value_at(value_row, columns.get("rate_unit"))

            evidence_items = []
            cell_specs = (
                ("quantity", "quantity", quantity_cell, quantity_value, _as_text(q_unit_value)),
                ("rate", "rate", rate_cell, rate_value, _as_text(r_unit_value)),
                ("amount", "amount", amount_cell, amount_value, "INR"),
            )
            for field_name, column_key, formula_cell, displayed_value, unit in cell_specs:
                if displayed_value is None:
                    continue
                number_format = getattr(formula_cell, "number_format", None) or "General"
                raw_value = _display_value(displayed_value, number_format)
                normalized = _decimal_value(displayed_value, number_format)
                cell_value = getattr(formula_cell, "value", None)
                formula_text = (
                    str(cell_value)
                    if isinstance(cell_value, str) and cell_value.startswith("=")
                    else None
                )
                cell_ref = getattr(formula_cell, "coordinate", None) or (
                    f"{get_column_letter(columns[column_key] + 1)}{row_number}"
                )
                evidence_identity = "|".join((
                    source_file.file_hash,
                    sheet_name,
                    cell_ref,
                    field_name,
                    raw_value,
                    formula_text or "",
                ))
                evidence_hash = sha256(evidence_identity.encode("utf-8")).hexdigest()
                evidence_items.append(Evidence(
                    evidence_id=f"ev_{evidence_hash}",
                    evidence_hash=evidence_hash,
                    source_file_id=source_file.source_file_id,
                    page=0,
                    locator=f"Worksheet {sheet_name}!{cell_ref} ({field_name})",
                    raw_value=raw_value,
                    normalized_value=str(normalized) if normalized is not None else None,
                    unit=unit,
                    extraction_method="openpyxl cell value/cache",
                    extraction_quality=ExtractionQuality.HIGH,
                    extraction_quality_reason=(
                        "Native workbook cell; cached displayed value and formula metadata are retained."
                    ),
                    snippet_text=(
                        f"Item {item_identifier or row_number}: {description}\n"
                        f"Cell {cell_ref}; formula: {formula_text or 'constant'}"
                    ),
                    table_id=sheet_name,
                    row_id=str(row_number),
                    worksheet_name=sheet_name,
                    cell_ref=cell_ref,
                    formula_text=formula_text,
                ))

            quantity = _decimal_value(
                quantity_value, getattr(quantity_cell, "number_format", None))
            rate = _decimal_value(
                rate_value, getattr(rate_cell, "number_format", None))
            amount = _decimal_value(
                amount_value, getattr(amount_cell, "number_format", None))
            rounding_places = _number_format_places(
                getattr(amount_cell, "number_format", None))
            issues = []
            if quantity is None:
                issues.append("QUANTITY_NOT_NUMERIC_OR_CACHED")
            if rate is None:
                issues.append("RATE_NOT_NUMERIC_OR_CACHED")
            if amount is None:
                issues.append("AMOUNT_NOT_NUMERIC_OR_CACHED")
            if rounding_places is None:
                issues.append("AMOUNT_ROUNDING_NOT_DECLARED_BY_CELL_FORMAT")
            rows.append(BoqRow(
                row_number=row_number,
                item_identifier=item_identifier,
                description=description,
                quantity=quantity,
                rate=rate,
                amount=amount,
                rounding_places=rounding_places,
                evidence=tuple(evidence_items),
                extraction_issues=tuple(issues),
            ))
        warnings = ("NO_ITEM_ROWS_FOUND",) if not rows else ()
        return BoqExtraction(sheet_name, header_row, tuple(rows), warnings)
    finally:
        formulas.close()
        values.close()


def _find_header_columns(
    worksheet: Any,
    aliases: dict[str, list[str]],
    scan_rows: int,
) -> tuple[dict[str, int], int | None]:
    normalized_aliases = {
        key: {_normalize_header(item) for item in items}
        for key, items in aliases.items()
    }
    for row_number, row in enumerate(
        worksheet.iter_rows(min_row=1, max_row=min(scan_rows, worksheet.max_row or scan_rows), values_only=True),
        start=1,
    ):
        headers = [_normalize_header(value) for value in row]
        matches: dict[str, list[int]] = {
            field: [index for index, value in enumerate(headers) if value in options]
            for field, options in normalized_aliases.items()
        }
        required = ("description", "quantity", "rate", "amount")
        if any(not matches.get(field) for field in required):
            continue
        columns = {field: indexes[0] for field, indexes in matches.items() if indexes}
        if "quantity_unit" in matches:
            quantity_col = columns["quantity"]
            rate_col = columns["rate"]
            columns["quantity_unit"] = next(
                (
                    index for index in matches["quantity_unit"]
                    if quantity_col < index < rate_col
                ),
                None,
            )
        if "rate_unit" in matches:
            rate_col = columns["rate"]
            amount_col = columns["amount"]
            columns["rate_unit"] = next(
                (index for index in matches["rate_unit"] if rate_col < index < amount_col),
                None,
            )
        return columns, row_number
    return {}, None


def _normalize_header(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def _value_at(row: tuple[Any, ...], column: int | None) -> Any:
    if column is None or column >= len(row):
        return None
    return row[column]


def _decimal_value(value: Any, number_format: str | None = None) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        numeric = Decimal(format(value, ".15g")) if isinstance(value, float) else Decimal(str(value))
        places = _number_format_places(number_format) if number_format else None
        if places is not None:
            numeric = numeric.quantize(
                Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP
            )
        return numeric
    except InvalidOperation:
        return None


def _as_text(value: Any) -> str | None:
    return str(value).strip() if value is not None and str(value).strip() else None


def _number_format_places(number_format: str) -> int | None:
    if not number_format or number_format.casefold() == "general":
        return None
    numeric_section = number_format.split(";", maxsplit=1)[0]
    format_tokens = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|_.|\*.', "", numeric_section)
    if "%" in format_tokens or re.search(r"(?i)[ymdhs]|e[+-]?[0#]+", format_tokens):
        return None
    if not re.search(r"[0#]", format_tokens):
        return None
    match = re.search(r"\.([0#]+)", format_tokens)
    return len(match.group(1)) if match else 0


def _display_value(value: Any, number_format: str) -> str:
    numeric = _decimal_value(value)
    if numeric is None:
        return str(value).strip()
    places = _number_format_places(number_format)
    if places is None:
        return str(numeric)
    rounded = numeric.quantize(
        Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP
    )
    use_grouping = "," in number_format.split(";", maxsplit=1)[0]
    return f"{rounded:,.{places}f}" if use_grouping else f"{rounded:.{places}f}"
