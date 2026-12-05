"""Synthetic workbook tests for optional, cell-cited BOQ arithmetic checks."""

from __future__ import annotations

from io import BytesIO
import unittest

from openpyxl import Workbook

from dpr_trace.adapters.excel_boq import extract_boq_rows
from dpr_trace.models import CheckOutcome
from dpr_trace.provenance import source_file_from_bytes
from dpr_trace.validation import _check_boq_row, create_check_run


RULE = {
    "rule_id": "R-BOQ-01",
    "version": "1.0.0",
    "sheet_name": "Abstract",
    "header_scan_rows": 10,
    "required_evidence_count": 3,
    "rounding_source": "amount_cell_number_format",
    "headers": {
        "item_identifier": ["item no"],
        "description": ["description"],
        "quantity": ["quantity"],
        "quantity_unit": ["unit"],
        "rate": ["rate"],
        "rate_unit": ["per"],
        "amount": ["amount"],
    },
}


def synthetic_workbook(amount_format: str = "#,##0.00") -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Abstract"
    sheet.append(["Item No", "Description", "Quantity", "Unit", "Rate", "Per", "Amount"])
    sheet.append([1, "Synthetic passing item", 2, "m", 10, "INR", 20.00])
    sheet.append([2, "Synthetic mismatch item", 2, "m", 10, "INR", 25.00])
    sheet.append([3, "Synthetic incomplete item", 3, "m", 8, "INR", None])
    sheet.append([4, "Synthetic float-cache item", 69.32000000000001, "m", 41599, "INR", 2883642.68])
    sheet.append([5, "Synthetic General-format float", 1047011.0700000001, "m", 10, "INR", 10470110.70])
    for row in range(2, 7):
        if row != 6:
            sheet.cell(row, 3).number_format = "0.00"
        sheet.cell(row, 5).number_format = "#,##0.00"
        sheet.cell(row, 7).number_format = amount_format
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


class BoqArithmeticTest(unittest.TestCase):
    def test_three_cell_evidence_drives_pass_finding_and_not_assessed(self) -> None:
        content = synthetic_workbook()
        source = source_file_from_bytes("synthetic.xlsx", content, page_count=0)
        extraction = extract_boq_rows(source, content, RULE)
        self.assertEqual(extraction.header_row, 1)
        self.assertEqual(len(extraction.rows), 5)

        run = create_check_run((source,), rule_pack_version="synthetic-test-v1.0")
        pass_result = _check_boq_row(run, extraction.rows[0], RULE, source)
        finding_result = _check_boq_row(run, extraction.rows[1], RULE, source)
        incomplete_result = _check_boq_row(run, extraction.rows[2], RULE, source)

        self.assertEqual(pass_result.outcome, CheckOutcome.PASS)
        self.assertEqual(len(pass_result.evidence_ids), 3)
        self.assertEqual(finding_result.outcome, CheckOutcome.FINDING)
        self.assertEqual(finding_result.details["calculated_amount"], "20.00")
        self.assertEqual(finding_result.details["source_amount"], "25.00")
        self.assertEqual(incomplete_result.outcome, CheckOutcome.NOT_ASSESSED)
        self.assertEqual(incomplete_result.not_assessed_reason, "EVIDENCE_CARDINALITY")
        float_cache_result = _check_boq_row(run, extraction.rows[3], RULE, source)
        self.assertEqual(float_cache_result.outcome, CheckOutcome.PASS)
        normalized_quantity = next(
            item.normalized_value for item in extraction.rows[3].evidence
            if item.cell_ref.startswith("C")
        )
        self.assertEqual(normalized_quantity, "69.32")
        general_format_result = _check_boq_row(run, extraction.rows[4], RULE, source)
        self.assertEqual(general_format_result.outcome, CheckOutcome.PASS)
        general_quantity = next(
            item for item in extraction.rows[4].evidence if item.cell_ref == "C6"
        )
        self.assertEqual(general_quantity.raw_value, "1047011.07")
        self.assertEqual(general_quantity.normalized_value, "1047011.07")

    def test_hash_mismatch_is_rejected_before_extraction(self) -> None:
        content = synthetic_workbook()
        source = source_file_from_bytes("synthetic.xlsx", content, page_count=0)
        with self.assertRaisesRegex(ValueError, "SOURCE_VERSION_HASH_MISMATCH"):
            extract_boq_rows(source, content + b"changed", RULE)

    def test_percentage_amount_format_is_not_treated_as_currency_rounding(self) -> None:
        content = synthetic_workbook("0.00%")
        source = source_file_from_bytes("synthetic.xlsx", content, page_count=0)
        extraction = extract_boq_rows(source, content, RULE)
        self.assertIn("AMOUNT_ROUNDING_NOT_DECLARED_BY_CELL_FORMAT", extraction.rows[0].extraction_issues)


if __name__ == "__main__":
    unittest.main()
