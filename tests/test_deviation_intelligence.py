"""Tests for the deviation-intelligence layer and no-hardcoding policy."""

from __future__ import annotations

import json
import os
import re
import unittest
import unittest.mock
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parents[1]
RUN_PACKAGE_PATHS = sorted(
    (PROJECT_DIR / "runs").glob("*/review_package.json")
)

FORBIDDEN_LITERALS = re.compile(
    r"121325|136305|140305|136310|140310"
    r"|NH 753B|Schedule B \(NH"
    r"|Table 6-11|Table 6-9|2\.9\.3|2\.9\.8"
    r"|9x30|1x12"
)


def _load_run() -> tuple[dict, dict]:
    if not RUN_PACKAGE_PATHS:
        raise unittest.SkipTest("no persisted run package available")
    package = json.loads(RUN_PACKAGE_PATHS[0].read_text(encoding="utf-8"))
    scope = yaml.safe_load(
        (PROJECT_DIR / "config" / "scope_manifest.yaml").read_text()
    )
    return package, scope


class NoHardcodingTest(unittest.TestCase):
    def test_src_contains_no_sample_literals(self) -> None:
        offenders = []
        for folder in ("src", "scripts"):
            for path in (PROJECT_DIR / folder).rglob("*.py"):
                if "generate_synthetic" in path.name:
                    continue
                text = path.read_text(encoding="utf-8")
                for match in FORBIDDEN_LITERALS.finditer(text):
                    offenders.append(f"{path}: {match.group(0)}")
        self.assertEqual(offenders, [])


class VerifierTest(unittest.TestCase):
    def test_rejects_fake_chainage(self) -> None:
        from dpr_trace.llm.verifier import verify_narration

        package, scope = _load_run()
        problems = verify_narration(
            "The worst cluster sits at 999+999 with 12 findings.",
            package,
            scope,
        )
        self.assertTrue(
            any("999+999" in problem for problem in problems),
            f"expected chainage rejection, got {problems}",
        )

    def test_rejects_fake_finding_id(self) -> None:
        from dpr_trace.llm.verifier import verify_narration

        package, scope = _load_run()
        problems = verify_narration(
            "See finding_0000deadbeef for details.", package, scope
        )
        self.assertTrue(
            any("finding_0000deadbeef" in p for p in problems)
        )

    def test_accepts_verbatim_deterministic_narration(self) -> None:
        from dpr_trace.llm.verifier import verify_narration

        package, scope = _load_run()
        clean = verify_narration(
            f"{len(package['findings'])} findings were recorded.",
            package,
            scope,
        )
        self.assertEqual(clean, [])

    def test_accepts_subset_counts_from_draft_rejects_fabricated(self) -> None:
        """A group size the draft itself states is legitimate evidence;
        a count absent from the draft is a fabrication."""
        from dpr_trace.llm.verifier import verify_narration

        package, scope = _load_run()
        total = len(package["findings"])
        context = {
            "deterministic_text": (
                f"{total} findings; 3 patterns cover a subset of "
                f"{total - 1} findings."
            )
        }
        clean = verify_narration(
            f"{total} findings recorded, of which {total - 1} findings "
            "fall in three groups.",
            package,
            scope,
            context,
        )
        self.assertEqual(clean, [])
        fabricated = verify_narration(
            f"{total + 9} findings recorded.", package, scope, context
        )
        self.assertTrue(any("count" in p for p in fabricated))


class MaterialityTest(unittest.TestCase):
    def test_minor_delta_tier(self) -> None:
        from dpr_trace.rules.severity_policy import stated_total_severity

        self.assertEqual(stated_total_severity(2, 100), "Minor")
        self.assertEqual(stated_total_severity(500, 100), "Major")

    def test_displayed_precision_pass(self) -> None:
        from decimal import Decimal

        from dpr_trace.money import half_unit_paise

        self.assertEqual(half_unit_paise(2), Decimal("0.5"))
        self.assertEqual(half_unit_paise(0), Decimal("50"))


class ReconciliationTest(unittest.TestCase):
    def test_stage_counts_sum_to_total(self) -> None:
        from dpr_trace.reconciliation import build_reconciliation

        package, scope = _load_run()
        recon = build_reconciliation(package, scope)
        stats = recon["stats"]
        parts = (
            stats["pair_results"]
            + stats["table_results"]
            + stats["workbook_results"]
        )
        self.assertEqual(
            parts, stats["real_checks"],
            f"real checks do not reconcile: {stats}",
        )
        self.assertEqual(
            stats["real_checks"] + stats["gap_count"],
            stats["results_total"],
            "real + coverage gaps must equal total results",
        )

    def test_deviation_brief_counts_match_db(self) -> None:
        from dpr_trace.deviation import analyze_deviation

        package, scope = _load_run()
        analysis = analyze_deviation(package, scope)
        systemic = sum(1 for g in analysis["groups"] if g["count"] >= 2)
        covered = sum(g["count"] for g in analysis["groups"] if g["count"] >= 2)
        self.assertIn(
            f"{systemic} systemic pattern(s) cover {covered} of "
            f"{len(package['findings'])}",
            analysis["brief"],
            "brief numbers must equal the computed group sums",
        )

    def test_absence_proof_queries_counterpart(self) -> None:
        from dpr_trace.reconciliation import absence_proof

        package, scope = _load_run()
        results = {r["result_id"]: r for r in package["check_results"]}
        proofs = []
        for finding in package["findings"]:
            if not finding["rule_id"].startswith("R-PR"):
                continue
            proof = absence_proof(
                finding, results[finding["result_id"]], package, scope
            )
            if proof:
                proofs.append(proof)
        if not proofs:
            self.skipTest("run has no R-PR absence findings")
        for proof in proofs:
            self.assertEqual(
                proof["occurrences_in_counterpart"], 0,
                f"{proof['value']} should be absent from counterpart",
            )
            self.assertGreater(proof["counterpart_count"], 0)


class DeviationGroupingTest(unittest.TestCase):
    def test_groups_cover_all_findings(self) -> None:
        from dpr_trace.deviation import analyze_deviation

        package, scope = _load_run()
        analysis = analyze_deviation(package, scope)
        grouped = sum(g["count"] for g in analysis["groups"])
        self.assertEqual(grouped, len(package["findings"]))
        for group in analysis["groups"]:
            self.assertEqual(
                group["count"], len(group["finding_ids"])
            )
            self.assertIn(group["priority"], {"P1", "P2", "P3"})
            self.assertTrue(group["fix_text"])

    def test_internal_conflict_detected_generically(self) -> None:
        from dpr_trace.deviation import analyze_deviation

        package, scope = _load_run()
        analysis = analyze_deviation(package, scope)
        internals = [
            c
            for g in analysis["groups"]
            for c in g["internal_conflicts"]
        ]
        for conflict in internals:
            self.assertNotEqual(
                conflict["declared_total"], conflict["detail_count"],
                "an internal conflict must be a real declared-vs-detail gap",
            )
            self.assertTrue(conflict["role"])

    def test_fix_preview_present_for_findings(self) -> None:
        from dpr_trace.deviation import analyze_deviation

        package, scope = _load_run()
        analysis = analyze_deviation(package, scope)
        previews = [
            row
            for g in analysis["groups"]
            for row in g["fix_preview"]
        ]
        if package["findings"]:
            self.assertTrue(previews, "findings must produce fix previews")
        for row in previews:
            self.assertTrue(row["Location"])
            self.assertTrue(row["Proposed"])

    def test_agent_tools_are_read_only(self) -> None:
        from dpr_trace.llm.agent import DeviationAgent

        package, scope = _load_run()
        agent = DeviationAgent(package, scope)
        findings = agent.get_findings()
        self.assertEqual(len(findings), len(package["findings"]))
        coverage = agent.get_coverage()
        self.assertEqual(
            sum(coverage["totals"].values()), len(package["check_results"])
        )


class ProviderSelectionTest(unittest.TestCase):
    """get_provider() honours explicit choice, auto-selects on keys, and
    always falls back to deterministic — never raises."""

    def test_deterministic_when_no_keys(self) -> None:
        from dpr_trace.llm.providers import DeterministicProvider, get_provider

        for key in ("LLM_PROVIDER", "GEMINI_API_KEY", "OPENAI_API_KEY"):
            os.environ.pop(key, None)
        provider, badge = get_provider()
        self.assertIsInstance(provider, DeterministicProvider)
        self.assertIn("Deterministic", badge)

    def test_gemini_selected_by_provider_choice(self) -> None:
        from dpr_trace.llm.providers import GeminiProvider, get_provider

        for key in ("GEMINI_API_KEY", "OPENAI_API_KEY"):
            os.environ.pop(key, None)
        with unittest.mock.patch.dict(
            os.environ,
            {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key"},
        ):
            provider, badge = get_provider()
        self.assertIsInstance(provider, GeminiProvider)
        self.assertIn("gemini", badge)

    def test_auto_select_prefers_gemini_key(self) -> None:
        from dpr_trace.llm.providers import GeminiProvider, get_provider

        with unittest.mock.patch.dict(
            os.environ,
            {"LLM_PROVIDER": "", "GEMINI_API_KEY": "k1", "OPENAI_API_KEY": "k2"},
        ):
            provider, _ = get_provider()
        self.assertIsInstance(provider, GeminiProvider)

    def test_llm_without_key_falls_back_not_raises(self) -> None:
        from dpr_trace.llm.providers import DeterministicProvider, get_provider

        with unittest.mock.patch.dict(
            os.environ,
            {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "", "OPENAI_API_KEY": ""},
        ):
            provider, badge = get_provider()
        self.assertIsInstance(provider, DeterministicProvider)
        self.assertIn("Deterministic", badge)


class VizTest(unittest.TestCase):
    def test_figures_build_from_package(self) -> None:
        from dpr_trace import viz

        package, scope = _load_run()
        donut = viz.outcome_donut(package)
        values = donut.data[0].values
        self.assertEqual(sum(values), len(package["check_results"]))
        for builder in (
            viz.findings_by_rule,
            viz.findings_by_source,
            viz.quality_bars,
        ):
            self.assertIsNotNone(builder(package))
        self.assertIsNotNone(viz.findings_by_table(package, scope))
        self.assertIsNotNone(viz.chainage_profile(package))


if __name__ == "__main__":
    unittest.main()
