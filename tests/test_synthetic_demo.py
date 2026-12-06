"""Generated synthetic project exercises the CLI and officer workbench."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import fitz
from streamlit.testing.v1 import AppTest


class SyntheticDemoTest(unittest.TestCase):
    def test_generated_project_runs_cli_and_officer_ui(self) -> None:
        repository_root = Path(__file__).resolve().parents[1]
        generator = repository_root / "scripts" / "generate_synthetic_demo.py"
        runner = repository_root / "scripts" / "validate_run.py"

        with tempfile.TemporaryDirectory(prefix="dpr-trace-synthetic-demo-") as temp:
            output = Path(temp) / "synthetic_demo"
            generated = subprocess.run(
                [sys.executable, str(generator), "--output-dir", str(output)],
                cwd=repository_root,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Synthetic demo created", generated.stdout)
            self.assertIn("no NHAI sample material", (output / "SYNTHETIC-ONLY.txt").read_text())

            manifest = json.loads((output / "data" / "manifest.json").read_text())
            input_dir = output / "input"
            for source in manifest["sources"] + manifest["inventory"]:
                payload = (input_dir / source["file_name"]).read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(), source["sha256"])

            cli_database = output / ".dpr_trace" / "cli.sqlite"
            cli_output = output / "cli_runs"
            cli = subprocess.run(
                [
                    sys.executable,
                    str(runner),
                    "--input-dir", str(input_dir),
                    "--manifest", str(output / "data" / "manifest.json"),
                    "--scope", str(output / "config" / "scope_manifest.yaml"),
                    "--rule-pack", str(output / "config" / "rules" / "r-ch-01.yaml"),
                    "--boq-rule", str(output / "config" / "rules" / "r-boq-01.yaml"),
                    "--boq-file", str(input_dir / "Synthetic Cost Estimate.xlsx"),
                    "--database", str(cli_database),
                    "--output-dir", str(cli_output),
                ],
                cwd=repository_root,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("PASS=4 | FINDING=3 | NOT_ASSESSED=2", cli.stdout)
            package_path = next(cli_output.glob("*/review_package.json"))
            package = json.loads(package_path.read_text())
            self.assertEqual(
                Counter(item["outcome"] for item in package["check_results"]),
                {"PASS": 4, "FINDING": 3, "NOT_ASSESSED": 2},
            )
            not_assessed = {
                item["check_id"]: item
                for item in package["check_results"]
                if item["outcome"] == "NOT_ASSESSED"
            }
            self.assertEqual(set(not_assessed), {"R-COMP-01", "R-CODE-01"})
            self.assertEqual(not_assessed["R-CODE-01"]["verdict_status"], "ABSTAINED")
            chainage_results = [
                item for item in package["check_results"] if item["check_id"] == "R-CH-01"
            ]
            self.assertEqual(
                [(item["outcome"], item["match_status"]) for item in chainage_results],
                [
                    ("PASS", "CONFIRMED_MATCH"),
                    ("FINDING", "CANDIDATE_MATCH"),
                    ("PASS", "CANDIDATE_MATCH"),
                ],
            )
            boq_finding = next(
                item for item in package["check_results"]
                if item["check_id"] == "R-BOQ-01" and item["outcome"] == "FINDING"
            )
            self.assertEqual(boq_finding["details"]["calculated_amount"], "4800.00")
            self.assertEqual(boq_finding["details"]["source_amount"], "4900.00")

            old_cwd = Path.cwd()
            try:
                os.chdir(output)
                app = AppTest.from_file(
                    str(repository_root / "src" / "dpr_trace" / "app.py"),
                    default_timeout=30,
                ).run()
                self.assertFalse(app.exception)
                self.assertTrue(any("Synthetic demo project" in item.value for item in app.warning))
                pdfs = [input_dir / source["file_name"] for source in manifest["sources"]]
                app.file_uploader[0].set_value([
                    (path.name, path.read_bytes(), "application/pdf") for path in pdfs
                ]).run()
                app.file_uploader[1].set_value((
                    "Synthetic Cost Estimate.xlsx",
                    (input_dir / "Synthetic Cost Estimate.xlsx").read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )).run()
                next(
                    button for button in app.button
                    if button.label == "Run configured validation"
                ).click().run()
                self.assertFalse(app.exception)
                self.assertEqual(
                    [tab.label for tab in app.tabs],
                    ["Overview", "Explore evidence", "Deviation Intelligence", "Drawing scan", "Copilot", "Officer review", "Export package", "Portfolio"],
                )
                self.assertEqual(
                    {item.label: item.value for item in app.metric},
                    {
                        "Checks recorded": "9",
                        "Pass": "4",
                        "Findings": "3",
                        "Not assessed": "2",
                    },
                )
                self.assertTrue({
                    "Download JSON package", "Download review PDF",
                } <= {item.label for item in app.get("download_button")})
                next(
                    item for item in app.text_area
                    if item.label == "Review note (required)"
                ).set_value("Synthetic workflow check; officer resolution required.")
                next(
                    button for button in app.button
                    if button.label == "Save review decision"
                ).click().run()
                self.assertFalse(app.exception)
                self.assertTrue(any("Decision saved to review history" in item.value for item in app.success))

                connection = sqlite3.connect(output / ".dpr_trace" / "dpr_trace.sqlite")
                try:
                    event = connection.execute(
                        """SELECT f.review_status, e.decision, e.reason
                           FROM review_event e JOIN finding f USING (finding_id)"""
                    ).fetchone()
                finally:
                    connection.close()
                self.assertEqual(event, (
                    "CONFIRMED",
                    "CONFIRMED",
                    "Synthetic workflow check; officer resolution required.",
                ))

                app.file_uploader[1].set_value(None).run()
                self.assertFalse(app.exception)
                self.assertTrue(any(
                    "different source set or rule pack" in item.value
                    for item in app.info
                ))
                self.assertFalse(any(
                    item.value == "3 · Review this run" for item in app.subheader
                ))
                app.file_uploader[1].set_value((
                    "Synthetic Cost Estimate.xlsx",
                    (input_dir / "Synthetic Cost Estimate.xlsx").read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )).run()
                self.assertFalse(app.exception)

                foreign_pdf = fitz.open()
                foreign_page = foreign_pdf.new_page()
                foreign_page.insert_text((50, 50), "Unlisted synthetic file")
                foreign_content = foreign_pdf.tobytes()
                foreign_pdf.close()
                app.file_uploader[0].set_value([
                    ("unlisted-a.pdf", foreign_content, "application/pdf"),
                    ("unlisted-b.pdf", foreign_content + b" ", "application/pdf"),
                ]).run()
                self.assertFalse(app.exception)
                self.assertTrue(any(
                    "Run blocked. No checks were run." in item.value for item in app.error
                ))
                self.assertTrue(any(
                    "unlisted-a.pdf" in item.value and "active manifest" in item.value
                    for item in app.warning
                ))
                self.assertFalse(any(
                    item.value == "3 · Review this run" for item in app.subheader
                ))
            finally:
                os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
