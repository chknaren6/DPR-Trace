"""Synthetic contract test for the BOQ golden-set evaluator."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class BoqGoldenEvaluatorTest(unittest.TestCase):
    def test_reports_denominators_for_fields_locators_formulas_and_arithmetic(self) -> None:
        repository_root = Path(__file__).resolve().parents[1]
        digest = "a" * 64
        source_id = f"sf_{digest}"
        evidence = []
        evidence_ids = []
        for field, cell_ref, raw, normalized, formula in (
            ("quantity", "B2", "2.00", "2.00", None),
            ("rate", "F2", "10.00", "10.00", None),
            ("amount", "H2", "20.00", "20.00", "=F2*B2"),
        ):
            evidence_id = f"ev_{field}"
            evidence_ids.append(evidence_id)
            evidence.append({
                "evidence_id": evidence_id,
                "source_file_id": source_id,
                "worksheet_name": "Abstract",
                "cell_ref": cell_ref,
                "row_id": "2",
                "table_id": "Abstract",
                "raw_value": raw,
                "normalized_value": normalized,
                "formula_text": formula,
            })
        package = {
            "source_files": [{"source_file_id": source_id, "file_hash": digest}],
            "evidence": evidence,
            "check_results": [{
                "check_id": "R-BOQ-01",
                "outcome": "PASS",
                "evidence_ids": evidence_ids,
                "details": {
                    "row_number": 2,
                    "quantity": "2.00",
                    "rate": "10.00",
                    "calculated_amount": "20.00",
                    "source_amount": "20.00",
                    "rounding_places": 2,
                },
            }],
        }
        golden = {
            "schema_version": "dpr-trace-boq-golden-v1.0",
            "source_id": "synthetic_boq",
            "worksheet_name": "Abstract",
            "rows": [{
                "row_number": 2,
                "rounding_places": 2,
                "cells": {
                    "quantity": {"cell_ref": "B2", "raw_value": "2.00"},
                    "rate": {"cell_ref": "F2", "raw_value": "10.00"},
                    "amount": {
                        "cell_ref": "H2", "raw_value": "20.00", "formula_text": "=F2*B2",
                    },
                },
            }],
        }
        manifest = {"inventory": [{
            "source_id": "synthetic_boq",
            "sha256": digest,
        }]}
        with tempfile.TemporaryDirectory(prefix="dpr-trace-boq-eval-") as temp:
            root = Path(temp)
            package_path = root / "package.json"
            golden_path = root / "golden.json"
            manifest_path = root / "manifest.json"
            package_path.write_text(json.dumps(package), encoding="utf-8")
            golden_path.write_text(json.dumps(golden), encoding="utf-8")
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(repository_root / "scripts" / "evaluate_boq_golden_set.py"),
                    str(package_path),
                    "--golden", str(golden_path),
                    "--manifest", str(manifest_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
        self.assertIn("BOQ cell extraction: 3/3", result.stdout)
        self.assertIn("Worksheet/cell/row locator: 3/3", result.stdout)
        self.assertIn("Amount formula reference: 1/1", result.stdout)
        self.assertIn("Recalculated row amount: 1/1", result.stdout)


if __name__ == "__main__":
    unittest.main()
