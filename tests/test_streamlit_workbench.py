"""Synthetic-only Streamlit smoke test for the complete officer workflow."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import fitz
import yaml
from streamlit.testing.v1 import AppTest

from dpr_trace.extractors.pdf import inspect_pdf


def make_schedule(chainages: tuple[str, str]) -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((48, 48), "Synthetic Schedule")
    page.insert_text((48, 80), "Sequence Chainage Structure Span Arrangement")
    for sequence, chainage in enumerate(chainages, start=1):
        page.insert_text(
            (48, 112 + sequence * 24),
            f"{sequence} {chainage} Demo Culvert 2x5",
        )
    page.insert_text((48, 220), "End Synthetic Schedule")
    content = document.tobytes()
    document.close()
    return content


class StreamlitWorkbenchTest(unittest.TestCase):
    def test_upload_validate_review_and_export_controls(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        left_content = make_schedule(("10+100", "10+200"))
        right_content = make_schedule(("10+150", "10+200"))
        left_source = inspect_pdf("synthetic-left.pdf", left_content)
        right_source = inspect_pdf("synthetic-right.pdf", right_content)

        with tempfile.TemporaryDirectory(prefix="dpr-trace-workbench-") as temp:
            root = Path(temp)
            config_dir = root / "config"
            rules_dir = config_dir / "rules"
            rules_dir.mkdir(parents=True)
            (root / "data").mkdir()
            (root / "schemas").symlink_to(repo_root / "schemas", target_is_directory=True)
            source_manifest = {
                "schema_version": "dpr-trace-source-manifest-v1.0",
                "sources": [
                    {
                        "source_id": "synthetic_left",
                        "role": "left",
                        "file_name": left_source.file_name,
                        "sha256": left_source.file_hash,
                        "page_count": left_source.page_count,
                    },
                    {
                        "source_id": "synthetic_right",
                        "role": "right",
                        "file_name": right_source.file_name,
                        "sha256": right_source.file_hash,
                        "page_count": right_source.page_count,
                    },
                ],
            }
            scope_manifest = {
                "schema_version": "dpr-trace-scope-v1.0",
                "rule_pack_version": "synthetic-test-v1.0",
                "source_ids_by_role": {
                    "left": "synthetic_left",
                    "right": "synthetic_right",
                },
                "tables": [
                    {
                        "table_id": f"{role}_table",
                        "role": role,
                        "locator_label": f"Synthetic {role} table",
                        "display_name": f"Synthetic {role.title()} Table",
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
                    "label": "Synthetic chainage comparison",
                }],
                "coverage_only_checks": [],
            }
            rule_config = {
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
            (root / "data" / "manifest.json").write_text(
                json.dumps(source_manifest), encoding="utf-8"
            )
            (config_dir / "scope_manifest.yaml").write_text(
                yaml.safe_dump(scope_manifest, sort_keys=False), encoding="utf-8"
            )
            (rules_dir / "r-ch-01.yaml").write_text(
                yaml.safe_dump(rule_config, sort_keys=False), encoding="utf-8"
            )

            old_cwd = Path.cwd()
            try:
                os.chdir(root)
                app = AppTest.from_file(
                    str(repo_root / "src" / "dpr_trace" / "app.py"),
                    default_timeout=30,
                ).run()
                self.assertFalse(app.exception)
                app.file_uploader[0].set_value([
                    (left_source.file_name, left_content, "application/pdf"),
                    (right_source.file_name, right_content, "application/pdf"),
                ]).run()
                self.assertFalse(app.exception)

                next(button for button in app.button if button.label == "Scan uploaded sources for candidate pages").click().run()
                self.assertFalse(app.exception)
                next(button for button in app.button if button.label == "Run configured validation").click().run()
                self.assertFalse(app.exception)
                self.assertTrue(any("Validation saved" in item.value for item in app.success))
                self.assertEqual(
                    {item.label: item.value for item in app.metric},
                    {"Chainage comparisons": "2", "Findings": "1", "Areas not assessed": "0"},
                )
                download_labels = {item.label for item in app.get("download_button")}
                self.assertTrue({"Download JSON package", "Download review PDF"} <= download_labels)

                next(
                    item for item in app.text_input
                    if item.label == "Search this run's extracted evidence"
                ).set_value("10+150").run()
                self.assertFalse(app.exception)
                next(item for item in app.text_area if item.label == "Review note (required)").set_value(
                    "Synthetic workbench test decision."
                )
                next(button for button in app.button if button.label == "Save review decision").click().run()
                self.assertFalse(app.exception)
                self.assertTrue(any("Decision saved to review history" in item.value for item in app.success))

                database = root / ".dpr_trace" / "dpr_trace.sqlite"
                with sqlite3.connect(database) as connection:
                    review_count = connection.execute(
                        "SELECT COUNT(*) FROM review_event"
                    ).fetchone()[0]
                self.assertEqual(review_count, 1)
            finally:
                os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
