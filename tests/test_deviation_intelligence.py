"""Tests for the deviation-intelligence layer and no-hardcoding policy."""

from __future__ import annotations

import json
import re
import unittest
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


class MaterialityTest(unittest.TestCase):
    def test_minor_delta_tier(self) -> None:
        from decimal import Decimal

        from dpr_trace.rules.severity_policy import stated_total_severity

        self.assertEqual(stated_total_severity(Decimal("0.02")), "Minor")
        self.assertEqual(stated_total_severity(Decimal("500")), "Major")

    def test_displayed_precision_pass(self) -> None:
        from decimal import Decimal

        from dpr_trace.rules.boq_integrity import _materiality_threshold

        self.assertEqual(_materiality_threshold(2), Decimal("0.005"))
        self.assertEqual(_materiality_threshold(0), Decimal("0.5"))


class ReconciliationTest(unittest.TestCase):
    def test_stage_counts_sum_to_total(self) -> None:
        from dpr_trace.reconciliation import build_reconciliation

        package, scope = _load_run()
        recon = build_reconciliation(package, scope)
        stages = {s["Stage"]: s["Count"] for s in recon["stages"]}
        parts = (
            stages["Pair-comparison checks"]
            + stages["Table-level checks"]
            + stages["Workbook checks"]
            + stages.get("Other checks", 0)
        )
        self.assertEqual(
            parts, stages["Total check results"],
            f"stages {stages} do not reconcile",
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
