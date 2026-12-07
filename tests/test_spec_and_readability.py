"""Spec-compliance (R-CODE-01), readability (R-TXT-01) and seeded-eval tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import fitz

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from dpr_trace.extractors.pdf import inspect_pdf, scan_text_layer  # noqa: E402
from dpr_trace.models import CheckOutcome  # noqa: E402
from dpr_trace.rules.spec_compliance import assess_spec_check  # noqa: E402
from dpr_trace.validation import create_check_run  # noqa: E402


def _pdf_with(lines: list[str]) -> bytes:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    for index, line in enumerate(lines):
        page.insert_text((48, 48 + index * 20), line, fontsize=10)
    payload = document.tobytes()
    document.close()
    return payload


def _rasterize(pdf_bytes: bytes) -> bytes:
    source = fitz.open(stream=pdf_bytes, filetype="pdf")
    rasterized = fitz.open()
    for page in source:
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        new_page = rasterized.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, pixmap=pixmap)
    payload = rasterized.tobytes(garbage=4, deflate=True)
    source.close()
    rasterized.close()
    return payload


def _run() -> object:
    return create_check_run((), project_reference="test")


class SpecComplianceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.content = _pdf_with([
            "Table 6-2 Key Features",
            "2 Road Length 56.228 km",
            "3 Design Speed 80-100 kmph",
        ])
        self.source = inspect_pdf("report.pdf", self.content)
        self.spec = {
            "check_id": "R-CODE-01",
            "label": "Design speed floor",
            "parameter": "design_speed",
            "page": 1,
            "anchor": "Design Speed",
            "comparator": "gte",
            "limit": [80],
            "unit": "kmph",
            "clause": {"code": "TEST-CODE", "section": "T-1", "text": "min 80"},
        }

    def test_compliant_cited_value_passes(self) -> None:
        outcome = assess_spec_check(_run(), self.spec, self.source, self.content, {})
        result = outcome.results[0]
        self.assertEqual(result.outcome, CheckOutcome.PASS)
        self.assertEqual(result.details["cited_value"], "80")
        self.assertEqual(result.details["clause"]["code"], "TEST-CODE")
        self.assertEqual(len(outcome.evidence), 1)
        self.assertEqual(outcome.evidence[0].raw_value, "80")

    def test_violation_produces_finding_with_clause(self) -> None:
        bad = _pdf_with(["3 Design Speed 60-70 kmph"])
        source = inspect_pdf("report.pdf", bad)
        outcome = assess_spec_check(_run(), self.spec, source, bad, {})
        result = outcome.results[0]
        self.assertEqual(result.outcome, CheckOutcome.FINDING)
        self.assertEqual(result.details["cited_value"], "60")
        self.assertEqual(len(outcome.findings), 1)
        self.assertIn("TEST-CODE", outcome.findings[0].suggested_action)

    def test_uncited_value_is_not_assessed(self) -> None:
        missing = _pdf_with(["Some unrelated table"])
        source = inspect_pdf("report.pdf", missing)
        outcome = assess_spec_check(_run(), self.spec, source, missing, {})
        self.assertEqual(outcome.results[0].outcome, CheckOutcome.NOT_ASSESSED)
        self.assertEqual(
            outcome.results[0].not_assessed_reason, "SPEC_ANCHOR_NOT_FOUND"
        )

    def test_between_comparator(self) -> None:
        spec = {
            **self.spec,
            "anchor": "Road Length",
            "comparator": "between",
            "limit": [50, 60],
        }
        outcome = assess_spec_check(_run(), spec, self.source, self.content, {})
        self.assertEqual(outcome.results[0].outcome, CheckOutcome.PASS)
        self.assertEqual(outcome.results[0].details["cited_value"], "56.228")


class ReadabilityTest(unittest.TestCase):
    def test_text_layer_scan_detects_rasterized_page(self) -> None:
        clean = _pdf_with(["A normal text page with words"])
        scanned = _rasterize(clean)
        self.assertTrue(scan_text_layer(clean)["fully_readable"])
        scan = scan_text_layer(scanned)
        self.assertFalse(scan["fully_readable"])
        self.assertEqual(scan["unreadable_pages"], [1])
        self.assertTrue(scan["pages"][0]["has_images"])


class SeededEvalTest(unittest.TestCase):
    """Smoke: the adversarial harness detects planted defects end-to-end."""

    def test_seeded_and_clean_variants(self) -> None:
        import seeded_defect_eval as seeded

        report = seeded.evaluate(seeded_runs=12, clean_runs=4, seed=7)
        self.assertEqual(report["seeded_defect_recall"], 1.0)
        self.assertEqual(report["clean_findings"], 0)
        self.assertGreater(report["seeded_defects"], 10)


if __name__ == "__main__":
    unittest.main()
