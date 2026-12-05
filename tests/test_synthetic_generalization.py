"""Synthetic-only integration test for manifest-driven matching and validation."""

from __future__ import annotations

import unittest

import fitz

from dpr_trace.extractors.pdf import inspect_pdf
from dpr_trace.validation import run_configured_validation


def synthetic_pdf(rows: list[tuple[int, str, str]]) -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((48, 48), "Synthetic Structure Schedule")
    page.insert_text((48, 80), "Sequence Chainage Structure Span Arrangement")
    for index, (sequence, chainage, arrangement) in enumerate(rows):
        if index == 0:
            # Exercise a span arrangement split across adjacent visual baselines.
            first, continuation = arrangement.split("+", maxsplit=1)
            page.insert_text((250, 106), f"{first.strip()} +")
            page.insert_text((48, 112), f"{sequence} {chainage} Demo Structure")
            page.insert_text((250, 119), continuation.strip())
        else:
            page.insert_text(
                (48, 112 + index * 24),
                f"{sequence} {chainage} Demo Structure {arrangement}",
            )
    page.insert_text((48, 220), "Synthetic Table End")
    content = document.tobytes()
    document.close()
    return content


class SyntheticGeneralizationTest(unittest.TestCase):
    def test_same_pipeline_handles_new_files_and_values(self) -> None:
        left_content = synthetic_pdf([
            (1, "10+100", "2x5+2x5"),
            (2, "10+200", "2x5+2x5"),
            (3, "20+100", "1x12"),
        ])
        right_content = synthetic_pdf([
            (1, "10+150", "2x5+2x5"),
            (2, "10+200", "2x5+2x5"),
            (3, "20+100", "1x12"),
        ])
        left_source = inspect_pdf("synthetic-left.pdf", left_content)
        right_source = inspect_pdf("synthetic-right.pdf", right_content)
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
            "rule_pack_version": "synthetic-test-v1.0",
            "source_ids_by_role": {"left": "synthetic_left", "right": "synthetic_right"},
            "tables": [
                {
                    "table_id": "left_table",
                    "role": "left",
                    "locator_label": "Synthetic left table",
                    "structure_type": "Demo Structure",
                    "pages": [{
                        "page": 1,
                        "start_after": "Synthetic Structure Schedule",
                        "stop_before": "Synthetic Table End",
                        "require_start": True,
                        "require_stop": True,
                    }],
                },
                {
                    "table_id": "right_table",
                    "role": "right",
                    "locator_label": "Synthetic right table",
                    "structure_type": "Demo Structure",
                    "pages": [{
                        "page": 1,
                        "start_after": "Synthetic Structure Schedule",
                        "stop_before": "Synthetic Table End",
                        "require_start": True,
                        "require_stop": True,
                    }],
                },
            ],
            "comparisons": [{
                "group_id": "synthetic_chainage",
                "left_table_id": "left_table",
                "right_table_id": "right_table",
                "rule_id": "R-CH-01",
                "label": "Synthetic chainage comparison",
            }],
        }
        rule_config = {
            "rule_id": "R-CH-01",
            "version": "1.0.0",
            "tested_field": "chainage",
            "identity_fields": ["structure_type", "span_arrangement"],
            "supporting_fields": ["sequence_number"],
            "unique_attribute_match": "CONFIRMED_MATCH",
            "ambiguous_attribute_match": "CANDIDATE_MATCH",
            "sequence_pairing": "candidate_only",
            "required_evidence_per_side": 1,
        }

        bundle = run_configured_validation(
            source_inputs={
                "left": (left_source, left_content),
                "right": (right_source, right_content),
            },
            source_manifest=source_manifest,
            scope_manifest=scope_manifest,
            rule_config=rule_config,
        )

        chainage_results = [result for result in bundle.results if result.check_id == "R-CH-01"]
        self.assertEqual(len(chainage_results), 3)
        first = next(result for result in chainage_results if result.details.get("delta_metres") == 50)
        self.assertEqual(first.outcome.value, "FINDING")
        self.assertEqual(first.match_status.value, "CANDIDATE_MATCH")
        self.assertEqual(first.details["match_basis"]["tested_field_excluded"], "chainage")
        self.assertEqual(
            first.details["match_basis"]["identity_values"]["span_arrangement"],
            {"left": "2x5+2x5", "right": "2x5+2x5"},
        )
        self.assertTrue(all(result.evidence_ids for result in chainage_results))
        self.assertEqual(len(bundle.findings), 1)


if __name__ == "__main__":
    unittest.main()
