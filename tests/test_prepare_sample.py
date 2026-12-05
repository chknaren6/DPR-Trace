"""Synthetic archive tests for private source-file preparation."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZIP_DEFLATED, ZipFile


def nested_archive(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


class PrepareSampleTest(unittest.TestCase):
    def test_extracts_only_pdf_sources_by_default_and_optional_inventory_on_request(self) -> None:
        repository_root = Path(__file__).resolve().parents[1]
        pdf_files = {
            "reports/main.pdf": b"synthetic report bytes",
            "reports/schedule.pdf": b"synthetic schedule bytes",
        }
        workbook_files = {"estimate/cost.xlsx": b"synthetic workbook bytes"}
        manifest = {
            "sources": [
                {
                    "source_id": source_id,
                    "role": role,
                    "file_name": file_name.rsplit("/", 1)[1],
                    "archive_group": "Reports",
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
                for (source_id, role), (file_name, content) in zip(
                    (("main", "main_report"), ("schedule", "schedule_b")),
                    pdf_files.items(),
                )
            ],
            "inventory": [{
                "source_id": "optional_cost",
                "file_name": "cost.xlsx",
                "archive_group": "Cost Estimate",
                "sha256": hashlib.sha256(next(iter(workbook_files.values()))).hexdigest(),
                "available_for_optional_validation": True,
            }],
        }

        with tempfile.TemporaryDirectory(prefix="dpr-trace-prepare-") as temp:
            root = Path(temp)
            report_archive = nested_archive(pdf_files)
            cost_archive = nested_archive(workbook_files)
            outer_path = root / "outer.zip"
            with ZipFile(outer_path, "w", compression=ZIP_DEFLATED) as outer:
                outer.writestr("Reports documents.zip", report_archive)
                outer.writestr("Cost Estimate files.zip", cost_archive)
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            default_output = root / "pdf-only"
            full_output = root / "with-inventory"

            command = [
                sys.executable,
                str(repository_root / "scripts" / "prepare_sample.py"),
                str(outer_path),
                "--manifest", str(manifest_path),
            ]
            subprocess.run(
                [*command, "--output", str(default_output)],
                capture_output=True,
                text=True,
                check=True,
            )
            subprocess.run(
                [*command, "--output", str(full_output), "--include-inventory"],
                capture_output=True,
                text=True,
                check=True,
            )

            self.assertEqual({path.name for path in default_output.iterdir()}, {"main.pdf", "schedule.pdf"})
            self.assertEqual(
                {path.name for path in full_output.iterdir()},
                {"main.pdf", "schedule.pdf", "cost.xlsx"},
            )
            self.assertEqual((full_output / "cost.xlsx").read_bytes(), b"synthetic workbook bytes")


if __name__ == "__main__":
    unittest.main()
