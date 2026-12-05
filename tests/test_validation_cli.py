"""Synthetic end-to-end test for the reproducible local validation command."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import fitz
import yaml

from dpr_trace.extractors.pdf import inspect_pdf


def make_schedule(chainage: str) -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((48, 48), "Synthetic Schedule")
    page.insert_text((48, 80), "Sequence Chainage Structure Span Arrangement")
    page.insert_text((48, 112), f"1 {chainage} Demo Culvert 2x5")
    page.insert_text((48, 160), "End Synthetic Schedule")
    content = document.tobytes()
    document.close()
    return content


class ValidationCliTest(unittest.TestCase):
    def test_local_files_create_database_and_portable_review_package(self) -> None:
        repository_root = Path(__file__).resolve().parents[1]
        left_content = make_schedule("10+100")
        right_content = make_schedule("10+150")
        left_source = inspect_pdf("left.pdf", left_content)
        right_source = inspect_pdf("right.pdf", right_content)

        with tempfile.TemporaryDirectory(prefix="dpr-trace-cli-") as temp:
            root = Path(temp)
            input_dir = root / "input"
            input_dir.mkdir()
            (input_dir / left_source.file_name).write_bytes(left_content)
            (input_dir / right_source.file_name).write_bytes(right_content)
            (root / "schemas").symlink_to(repository_root / "schemas", target_is_directory=True)
            config_dir = root / "config" / "rules"
            config_dir.mkdir(parents=True)
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps({
                "schema_version": "dpr-trace-source-manifest-v1.0",
                "sources": [
                    {
                        "source_id": "left",
                        "role": "left",
                        "file_name": left_source.file_name,
                        "sha256": left_source.file_hash,
                        "page_count": left_source.page_count,
                    },
                    {
                        "source_id": "right",
                        "role": "right",
                        "file_name": right_source.file_name,
                        "sha256": right_source.file_hash,
                        "page_count": right_source.page_count,
                    },
                ],
            }), encoding="utf-8")
            scope_path = root / "scope.yaml"
            scope_path.write_text(yaml.safe_dump({
                "schema_version": "dpr-trace-scope-v1.0",
                "rule_pack_version": "synthetic-cli-v1.0",
                "source_ids_by_role": {"left": "left", "right": "right"},
                "tables": [
                    {
                        "table_id": f"{role}_table",
                        "role": role,
                        "locator_label": f"Synthetic {role} schedule",
                        "display_name": f"Synthetic {role.title()} Schedule",
                        "structure_type": "Demo Culvert",
                        "pages": [{
                            "page": 1,
                            "start_after": "Synthetic Schedule",
                            "stop_before": "End Synthetic Schedule",
                            "require_start": True,
                            "require_stop": True,
                        }],
                    }
                    for role in ("left", "right")
                ],
                "comparisons": [{
                    "group_id": "synthetic_chainage",
                    "left_table_id": "left_table",
                    "right_table_id": "right_table",
                    "rule_id": "R-CH-01",
                    "label": "Synthetic comparison",
                }],
                "coverage_only_checks": [],
            }, sort_keys=False), encoding="utf-8")
            rule_path = config_dir / "r-ch-01.yaml"
            rule_path.write_text(yaml.safe_dump({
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
            }, sort_keys=False), encoding="utf-8")

            output_dir = root / "runs"
            database_path = root / "ledger.sqlite"
            environment = os.environ.copy()
            environment["PYTHONPATH"] = str(repository_root / "src")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(repository_root / "scripts" / "validate_run.py"),
                    "--input-dir", str(input_dir),
                    "--manifest", str(manifest_path),
                    "--scope", str(scope_path),
                    "--rule-pack", str(rule_path),
                    "--database", str(database_path),
                    "--output-dir", str(output_dir),
                    "--project-reference", "SYNTHETIC-CLI-TEST",
                ],
                cwd=root,
                env=environment,
                capture_output=True,
                text=True,
                check=True,
            )

            run_line = next(line for line in completed.stdout.splitlines() if line.startswith("Run: "))
            run_id = run_line.removeprefix("Run: ")
            run_dir = output_dir / run_id
            package_path = run_dir / "review_package.json"
            package = json.loads(package_path.read_text(encoding="utf-8"))
            self.assertTrue(database_path.is_file())
            self.assertTrue((run_dir / "review_package.pdf").stat().st_size > 0)
            self.assertEqual(package["project_reference"], "SYNTHETIC-CLI-TEST")
            self.assertEqual([result["outcome"] for result in package["check_results"]], ["FINDING"])
            self.assertEqual(len(package["findings"]), 1)
            self.assertEqual(len(package["findings"][0]["evidence_ids"]), 2)


if __name__ == "__main__":
    unittest.main()
