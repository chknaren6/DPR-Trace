"""Assurance Suite: seal, ledger, workflow, materiality, MUS, forensics, roll-forward.

Runs against the generated engagement demo (≈1,200 estimate items with
planted, documented anomalies) so every statistic is exercised on a
population large enough for the methodology to mean something.
"""

from __future__ import annotations

import copy
import importlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from generate_engagement_demo import generate_engagement_demo, run_validation  # noqa: E402

from dpr_trace.assurance import workflow  # noqa: E402
from dpr_trace.assurance.cockpit import build_assurance  # noqa: E402
from dpr_trace.assurance.engagement import load_engagement_config  # noqa: E402
from dpr_trace.assurance.forensics import (  # noqa: E402
    binomial_upper_tail,
    chi_square_sf,
    forensic_analytics,
)
from dpr_trace.assurance.materiality import compute_materiality, summary_of_differences  # noqa: E402
from dpr_trace.assurance.population import boq_population  # noqa: E402
from dpr_trace.assurance.report import render_factual_findings_pdf  # noqa: E402
from dpr_trace.assurance.rollforward import compare_runs  # noqa: E402
from dpr_trace.assurance.sampling import (  # noqa: E402
    evaluate_sample,
    plan_sample,
    poisson_upper_limit,
)
from dpr_trace.assurance.seal import content_seal, inclusion_proof, verify_inclusion  # noqa: E402
from dpr_trace.assurance.workpaper import build_workpaper  # noqa: E402
from dpr_trace.configuration import load_yaml  # noqa: E402
from dpr_trace.models import ReviewStatus  # noqa: E402
from dpr_trace.storage import (  # noqa: E402
    FileLockedError,
    governance_genesis,
    list_governance_events,
    load_review_package,
    record_review_decision,
    verify_governance_chain,
)

_TEMP: tempfile.TemporaryDirectory | None = None
ROOT: Path
DATABASE: Path
RUN_ID: str
PACKAGE: dict
SCOPE: dict
CONFIG: dict
KEY: dict


def setUpModule() -> None:
    global _TEMP, ROOT, DATABASE, RUN_ID, PACKAGE, SCOPE, CONFIG, KEY
    _TEMP = tempfile.TemporaryDirectory(prefix="dpr-trace-assurance-")
    ROOT = Path(_TEMP.name) / "engagement"
    KEY = generate_engagement_demo(ROOT)["answer_key"]
    outcome = run_validation(ROOT)
    DATABASE, RUN_ID = outcome["database"], outcome["run_id"]
    PACKAGE = load_review_package(DATABASE, RUN_ID)
    SCOPE = load_yaml(ROOT / "config" / "scope_manifest.yaml")
    CONFIG = load_engagement_config(ROOT / "config" / "engagement.yaml")


def tearDownModule() -> None:
    if _TEMP is not None:
        _TEMP.cleanup()


class _IsolatedLedger(unittest.TestCase):
    """Each test gets its own copy of the run database."""

    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory(prefix="dpr-trace-ledger-")
        self.db = Path(self._dir.name) / "ledger.sqlite"
        shutil.copy(DATABASE, self.db)
        self.root = content_seal(PACKAGE)["root"]

    def tearDown(self) -> None:
        self._dir.cleanup()

    def events(self) -> list[dict]:
        return list_governance_events(self.db, RUN_ID)


class EngagementDemoTest(unittest.TestCase):
    def test_demo_plants_the_documented_defects(self) -> None:
        counts = {"PASS": 0, "FINDING": 0, "NOT_ASSESSED": 0}
        for result in PACKAGE["check_results"]:
            counts[result["outcome"]] += 1
        self.assertGreater(counts["PASS"], 1200)
        self.assertEqual(len(PACKAGE["findings"]), 16)
        rules = {r["check_id"] for r in PACKAGE["check_results"] if r["outcome"] == "FINDING"}
        self.assertEqual(rules, {"R-CH-01", "R-ST-01", "R-PR-01", "R-CNT-01", "R-CODE-01", "R-BOQ-01", "R-BOQ-02"})
        self.assertEqual(len(KEY["structure_defects"]), 6)
        self.assertEqual(KEY["boq_items"], 1201)

    def test_generation_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            again = generate_engagement_demo(Path(temp) / "x")["answer_key"]
        self.assertEqual(again["stated_total_inr"], KEY["stated_total_inr"])
        self.assertEqual(again["estimate_anomalies"], KEY["estimate_anomalies"])

    def test_refuses_unmarked_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "keep.txt").write_text("user data")
            with self.assertRaises(ValueError):
                generate_engagement_demo(Path(temp))


class SealTest(unittest.TestCase):
    def test_root_is_deterministic_and_counts_every_record(self) -> None:
        seal = content_seal(PACKAGE)
        self.assertEqual(seal, content_seal(copy.deepcopy(PACKAGE)))
        self.assertEqual(len(seal["root"]), 64)
        self.assertEqual(seal["components"]["evidence"], len(PACKAGE["evidence"]))
        self.assertEqual(seal["components"]["finding"], len(PACKAGE["findings"]))

    def test_any_content_edit_changes_root_but_review_status_does_not(self) -> None:
        root = content_seal(PACKAGE)["root"]
        tampered = copy.deepcopy(PACKAGE)
        tampered["evidence"][100]["raw_value"] = "999"
        self.assertNotEqual(content_seal(tampered)["root"], root)
        reviewed = copy.deepcopy(PACKAGE)
        reviewed["findings"][0]["review_status"] = "CONFIRMED"
        self.assertEqual(content_seal(reviewed)["root"], root)

    def test_inclusion_proofs_verify_and_fail_when_altered(self) -> None:
        root = content_seal(PACKAGE)["root"]
        for record_id in (PACKAGE["findings"][3]["finding_id"], PACKAGE["evidence"][-1]["evidence_id"],
                          PACKAGE["check_results"][0]["result_id"]):
            proof = inclusion_proof(PACKAGE, record_id)
            self.assertTrue(proof["verified"])
            self.assertEqual(proof["root"], root)
            bad = copy.deepcopy(proof["path"])
            bad[0]["hash"] = "00" * 32
            self.assertFalse(verify_inclusion(proof["leaf"], bad, root))
        with self.assertRaises(KeyError):
            inclusion_proof(PACKAGE, "not-a-record")


class LedgerTest(_IsolatedLedger):
    def _seed(self) -> None:
        workflow.sign_off(self.db, RUN_ID, self.root, CONFIG, section="A", role="PREPARER", actor="Asha Rao")
        workflow.raise_note(self.db, RUN_ID, self.root, CONFIG, target="A", text="Check hashes", actor="Vikram Shah")
        record_review_decision(self.db, PACKAGE["findings"][0]["finding_id"], ReviewStatus.CONFIRMED,
                               "Agreed to cited evidence.", actor_label="Vikram Shah")

    def test_chain_verifies_and_is_anchored_to_the_seal(self) -> None:
        self._seed()
        events = self.events()
        self.assertEqual([e["event_type"] for e in events], ["SIGNOFF", "NOTE_RAISED", "DECISION"])
        self.assertEqual(events[0]["prev_hash"], governance_genesis(RUN_ID, self.root))
        result = verify_governance_chain(events, RUN_ID, self.root)
        self.assertTrue(result["ok"])
        self.assertEqual(result["head"], events[-1]["entry_hash"])
        wrong_seal = verify_governance_chain(events, RUN_ID, "ab" * 32)
        self.assertEqual(wrong_seal["code"], "GENESIS_MISMATCH")

    def test_tampering_is_detected(self) -> None:
        self._seed()
        events = self.events()
        edited = copy.deepcopy(events)
        edited[1]["payload"]["text"] = "Nothing to see"
        self.assertEqual(verify_governance_chain(edited, RUN_ID, self.root)["code"], "ENTRY_TAMPERED")
        dropped = [events[0], events[2]]
        self.assertEqual(verify_governance_chain(dropped, RUN_ID, self.root)["code"], "BROKEN_LINK")

    def test_database_rejects_update_and_delete(self) -> None:
        self._seed()
        connection = sqlite3.connect(self.db)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                connection.execute("UPDATE governance_event SET actor = 'Mallory'")
            with self.assertRaises(sqlite3.DatabaseError):
                connection.execute("DELETE FROM governance_event")
        finally:
            connection.close()


class WorkflowTest(_IsolatedLedger):
    def sign(self, section, role, actor):
        return workflow.sign_off(self.db, RUN_ID, self.root, CONFIG, section=section, role=role, actor=actor)

    def test_maker_checker_and_segregation_of_duties(self) -> None:
        with self.assertRaisesRegex(ValueError, "preparer before review"):
            self.sign("A", "REVIEWER", "Vikram Shah")
        self.sign("A", "PREPARER", "Asha Rao")
        with self.assertRaisesRegex(ValueError, "already prepared"):
            self.sign("A", "PREPARER", "Someone Else")
        with self.assertRaisesRegex(ValueError, "Segregation"):
            self.sign("A", "REVIEWER", "  asha RAO ")
        self.sign("A", "REVIEWER", "Vikram Shah")
        with self.assertRaisesRegex(ValueError, "Unknown workpaper section"):
            self.sign("Z", "PREPARER", "Asha Rao")
        state = workflow.derive_state(self.events(), CONFIG)
        self.assertEqual(state["status"], "IN_REVIEW")
        self.assertEqual(state["signoffs_done"], 2)

    def test_review_notes_block_review_until_cleared_by_raiser(self) -> None:
        self.sign("D", "PREPARER", "Asha Rao")
        note = workflow.raise_note(self.db, RUN_ID, self.root, CONFIG, target="d", text="Foot the total", actor="Vikram Shah")
        self.assertEqual(note["note_id"], "RN-001")
        with self.assertRaisesRegex(ValueError, "open review note"):
            self.sign("D", "REVIEWER", "Vikram Shah")
        workflow.respond_note(self.db, RUN_ID, self.root, CONFIG, note_id="RN-001", text="Footed", actor="Asha Rao")
        with self.assertRaisesRegex(ValueError, "Only the reviewer"):
            workflow.clear_note(self.db, RUN_ID, self.root, CONFIG, note_id="RN-001", actor="Asha Rao")
        workflow.clear_note(self.db, RUN_ID, self.root, CONFIG, note_id="RN-001", actor="Vikram Shah")
        with self.assertRaisesRegex(ValueError, "already cleared"):
            workflow.clear_note(self.db, RUN_ID, self.root, CONFIG, note_id="RN-001", actor="Vikram Shah")
        self.sign("D", "REVIEWER", "Vikram Shah")

    def test_partner_gates_and_archive_lock(self) -> None:
        codes = [s["code"] for s in CONFIG["sections"]]
        for code in codes:
            self.sign(code, "PREPARER", "Asha Rao")
        with self.assertRaisesRegex(ValueError, "not prepared and reviewed"):
            self.sign("ENGAGEMENT", "PARTNER", "Meera Nair")
        for code in codes:
            self.sign(code, "REVIEWER", "Vikram Shah")
        with self.assertRaisesRegex(ValueError, "no recorded disposition"):
            self.sign("ENGAGEMENT", "PARTNER", "Meera Nair")
        for finding in PACKAGE["findings"]:
            record_review_decision(self.db, finding["finding_id"], ReviewStatus.CONFIRMED, "Agreed.", actor_label="Vikram Shah")
        with self.assertRaisesRegex(ValueError, "Segregation"):
            self.sign("ENGAGEMENT", "PARTNER", "Asha Rao")
        with self.assertRaisesRegex(ValueError, "section ENGAGEMENT"):
            self.sign("A", "PARTNER", "Meera Nair")
        self.sign("ENGAGEMENT", "PARTNER", "Meera Nair")
        state = workflow.derive_state(self.events(), CONFIG)
        self.assertEqual(state["status"], "ARCHIVED")
        self.assertTrue(state["locked"])
        with self.assertRaises(FileLockedError):
            workflow.raise_note(self.db, RUN_ID, self.root, CONFIG, target="A", text="late", actor="Vikram Shah")
        with self.assertRaises(FileLockedError):
            record_review_decision(self.db, PACKAGE["findings"][0]["finding_id"], ReviewStatus.DISMISSED, "late")
        self.assertTrue(verify_governance_chain(self.events(), RUN_ID, self.root)["ok"])

    def test_responses_and_vouching_validate_their_inputs(self) -> None:
        finding = PACKAGE["findings"][0]["finding_id"]
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            workflow.record_management_response(self.db, RUN_ID, self.root, finding_id=finding, response="Fix",
                                                owner="Consultant", target_date="31/01/2027", actor="A")
        with self.assertRaisesRegex(ValueError, "not in this run"):
            workflow.record_management_response(self.db, RUN_ID, self.root, finding_id="finding_x", response="Fix",
                                                owner="Consultant", target_date=None, actor="A")
        workflow.record_management_response(self.db, RUN_ID, self.root, finding_id=finding, response="Fix in R2",
                                            owner="Consultant", target_date="2027-01-31", actor="Asha Rao")
        not_boq = next(r for r in PACKAGE["check_results"] if r["check_id"] != "R-BOQ-01")["result_id"]
        with self.assertRaisesRegex(ValueError, "R-BOQ-01"):
            workflow.record_vouching(self.db, RUN_ID, self.root, result_id=not_boq, vouched_inr="10", note=None, actor="A")
        boq = next(r for r in PACKAGE["check_results"] if r["check_id"] == "R-BOQ-01")["result_id"]
        with self.assertRaisesRegex(ValueError, "negative"):
            workflow.record_vouching(self.db, RUN_ID, self.root, result_id=boq, vouched_inr="-5", note=None, actor="A")
        workflow.record_vouching(self.db, RUN_ID, self.root, result_id=boq, vouched_inr="1,234.565", note=None, actor="A")
        state = workflow.derive_state(self.events(), CONFIG)
        self.assertEqual(state["vouching"][boq]["vouched_paise"], 123457)
        self.assertIn(finding, state["responses"])


class MaterialityTest(unittest.TestCase):
    def test_benchmark_is_the_cited_stated_total_in_integer_paise(self) -> None:
        materiality = compute_materiality(PACKAGE, CONFIG)
        self.assertEqual(materiality["benchmark"]["basis"], "STATED_TOTAL")
        stated = int(Decimal(KEY["stated_total_inr"]) * 100)
        self.assertEqual(materiality["benchmark"]["paise"], stated)
        self.assertEqual(materiality["overall_paise"], int((Decimal(stated) * Decimal("0.02")).to_integral_value()))
        for key in ("overall_paise", "performance_paise", "clearly_trivial_paise"):
            self.assertIsInstance(materiality[key], int)
        self.assertLess(materiality["clearly_trivial_paise"], materiality["performance_paise"])
        self.assertLess(materiality["performance_paise"], materiality["overall_paise"])

    def test_summary_of_differences_classifies_planted_misstatements(self) -> None:
        materiality = compute_materiality(PACKAGE, CONFIG)
        sad = summary_of_differences(PACKAGE, CONFIG, materiality)
        types = [row["type"] for row in sad["rows"]]
        self.assertEqual(types.count("Factual"), 5)      # 4 arithmetic + footing
        self.assertEqual(types.count("Judgmental"), 2)   # 2 duplicate pairs
        trivial = [row for row in sad["rows"] if row["clearly_trivial"]]
        self.assertTrue(all(abs(r["amount_paise"]) < materiality["clearly_trivial_paise"] for r in trivial))
        self.assertEqual(sad["gross_paise"], sum(abs(r["amount_paise"]) for r in sad["rows"] if r["accumulated"]))
        self.assertEqual(sad["indicator"], "ABOVE_PERFORMANCE_MATERIALITY")
        self.assertTrue(sad["partner_judgement_required"])


class SamplingTest(unittest.TestCase):
    def test_poisson_factors_match_aicpa_tables(self) -> None:
        expected = {("0.95", 0): "2.9957", ("0.95", 1): "4.7439", ("0.95", 2): "6.2958",
                    ("0.90", 0): "2.3026", ("0.90", 1): "3.8897", ("0.80", 0): "1.6094"}
        for (confidence, errors), factor in expected.items():
            self.assertEqual(poisson_upper_limit(errors, confidence), Decimal(factor))

    def test_plan_is_reproducible_and_seed_sensitive(self) -> None:
        materiality = compute_materiality(PACKAGE, CONFIG)
        plan = plan_sample(PACKAGE, CONFIG, materiality)
        again = plan_sample(PACKAGE, CONFIG, materiality)
        self.assertEqual([s["result_id"] for s in plan["sample"]], [s["result_id"] for s in again["sample"]])
        other = plan_sample(PACKAGE, CONFIG, materiality, seed="second-draw")
        self.assertNotEqual(plan["random_start_paise"], other["random_start_paise"])
        interval = plan["interval_paise"]
        self.assertTrue(all(s["book_paise"] >= interval for s in plan["sample"] if s["top_stratum"]))
        population = boq_population(PACKAGE)
        big = {i["result_id"] for i in population["items"] if i["book_paise"] >= interval}
        self.assertTrue(big <= {s["result_id"] for s in plan["sample"]})

    def test_sample_size_formula(self) -> None:
        materiality = compute_materiality(PACKAGE, CONFIG)
        plan = plan_sample(PACKAGE, CONFIG, materiality, confidence="0.95", expected_pct="0")
        book, tolerable = Decimal(plan["book_value_paise"]), Decimal(plan["tolerable_paise"])
        expected_n = int((book * Decimal("2.9957") / tolerable).to_integral_value(rounding="ROUND_CEILING"))
        self.assertEqual(plan["planned_sample_size"], expected_n)

    def test_evaluation_bounds(self) -> None:
        materiality = compute_materiality(PACKAGE, CONFIG)
        plan = plan_sample(PACKAGE, CONFIG, materiality)
        clean = evaluate_sample(plan, {s["result_id"]: {"vouched_paise": s["arithmetic_paise"]} for s in plan["sample"]})
        self.assertEqual(clean["conclusion"], "SUPPORTS")
        expected_bp = int((Decimal(plan["interval_paise"]) * poisson_upper_limit(0, str(plan["confidence"]))).to_integral_value())
        self.assertAlmostEqual(clean["overstatement"]["upper_limit_paise"], expected_bp, delta=1)
        lower = next(s for s in plan["sample"] if not s["top_stratum"])
        vouching = {s["result_id"]: {"vouched_paise": s["arithmetic_paise"]} for s in plan["sample"]}
        vouching[lower["result_id"]] = {"vouched_paise": lower["arithmetic_paise"] // 2}
        tainted = evaluate_sample(plan, vouching)
        self.assertEqual(tainted["exceptions"], 1)
        self.assertGreater(tainted["overstatement"]["upper_limit_paise"], clean["overstatement"]["upper_limit_paise"])
        pending = evaluate_sample(plan, {})
        self.assertEqual(pending["conclusion"], "NOT_STARTED")


class ForensicsTest(unittest.TestCase):
    def test_distribution_functions(self) -> None:
        self.assertAlmostEqual(chi_square_sf(15.507, 8), 0.05, places=3)
        self.assertAlmostEqual(chi_square_sf(112.022, 89), 0.05, places=3)
        self.assertAlmostEqual(binomial_upper_tail(8, 10), 56 / 1024, places=6)

    def test_planted_signals_are_found_and_clean_data_conforms(self) -> None:
        forensics = forensic_analytics(PACKAGE, CONFIG)
        self.assertEqual(forensics["benford_first_digit"]["conformity"], "Close conformity")
        cliff = next(t for t in forensics["threshold_avoidance"] if t["threshold_paise"] == 50000000)
        self.assertEqual(cliff["status"], "FLAGGED")
        self.assertLess(cliff["p_value"], 0.05)
        steel = [g for g in forensics["same_same_different"] if "Fe500D in superstructure" in g["description"]]
        self.assertEqual(len(steel), 1)
        self.assertEqual([r["rate"] for r in steel[0]["rows"] if r["outlier"]], ["98600.00"])
        self.assertEqual(forensics["number_duplication"][0]["count"], 4)
        self.assertEqual(forensics["overall_level"], "red")


class RollForwardTest(unittest.TestCase):
    def test_compare_classifies_resolved_persisting_new(self) -> None:
        same = compare_runs(PACKAGE, PACKAGE)
        self.assertEqual(len(same["persisting"]), len(PACKAGE["findings"]))
        self.assertEqual(same["clearance_rate_pct"], 0.0)
        later = copy.deepcopy(PACKAGE)
        gone = later["findings"].pop(0)
        later["run"]["run_id"] = "run_later"
        result = compare_runs(PACKAGE, later)
        self.assertEqual(len(result["resolved"]), 1)
        self.assertEqual(result["resolved"][0]["finding_id"], gone["finding_id"])
        reverse = compare_runs(later, PACKAGE)
        self.assertEqual(len(reverse["new"]), 1)


class DeliverablesTest(unittest.TestCase):
    def test_cockpit_workpaper_and_report(self) -> None:
        view = build_assurance(PACKAGE, SCOPE, CONFIG, list_governance_events(DATABASE, RUN_ID))
        self.assertEqual({t["key"] for t in view["tiles"]},
                         {"validation", "materiality", "sampling", "forensics", "assertions", "review", "integrity"})
        self.assertEqual(view["overall_level"], "red")
        self.assertEqual(view["register"]["ratings"]["High"], 3)
        workbook = build_workpaper(view, PACKAGE, [])
        from openpyxl import load_workbook

        names = load_workbook(io.BytesIO(workbook)).sheetnames
        self.assertEqual(names[:5], ["Cover", "Lead", "Issues", "Materiality & SAD", "MUS sample"])
        pdf = render_factual_findings_pdf(view, PACKAGE)
        self.assertTrue(pdf.startswith(b"%PDF"))


class EdgeCaseTest(unittest.TestCase):
    def test_full_examination_plan_renders_everywhere(self) -> None:
        view = build_assurance(PACKAGE, SCOPE, CONFIG, [], sampling_overrides={"tolerable_inr": "1000"})
        plan = view["sampling"]["plan"]
        self.assertIsNone(plan["interval_paise"])
        self.assertEqual(plan["planned_sample_size"], boq_population(PACKAGE)["item_count"])
        self.assertGreater(plan["required_sample_size"], plan["planned_sample_size"])
        self.assertTrue(render_factual_findings_pdf(view, PACKAGE).startswith(b"%PDF"))
        self.assertTrue(build_workpaper(view, PACKAGE, []))

    def test_run_without_estimate_abstains_instead_of_guessing(self) -> None:
        stripped = copy.deepcopy(PACKAGE)
        stripped["check_results"] = [r for r in stripped["check_results"] if not r["check_id"].startswith("R-BOQ")]
        kept = {r["result_id"] for r in stripped["check_results"]}
        stripped["findings"] = [f for f in stripped["findings"] if f["result_id"] in kept]
        view = build_assurance(stripped, SCOPE, CONFIG, [])
        self.assertEqual(view["materiality"]["status"], "NOT_ASSESSABLE")
        self.assertEqual(view["sampling"]["plan"]["status"], "NOT_ASSESSABLE")
        self.assertNotEqual(view["forensics"]["status"], "TESTED")
        self.assertEqual({t["key"]: t["level"] for t in view["tiles"]}["materiality"], "grey")
        self.assertTrue(render_factual_findings_pdf(view, stripped).startswith(b"%PDF"))
        self.assertTrue(build_workpaper(view, stripped, []))


class AssuranceApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory(prefix="dpr-trace-assurance-api-")
        self.root = Path(self._dir.name) / "project"
        shutil.copytree(ROOT, self.root)
        self._old_env = os.environ.get("DPR_TRACE_PROJECT")
        os.environ["DPR_TRACE_PROJECT"] = str(self.root)
        from dpr_trace import server

        self.server = importlib.reload(server)
        from fastapi.testclient import TestClient

        self.client = TestClient(self.server.app)

    def tearDown(self) -> None:
        if self._old_env is None:
            os.environ.pop("DPR_TRACE_PROJECT", None)
        else:
            os.environ["DPR_TRACE_PROJECT"] = self._old_env
        from dpr_trace import server

        importlib.reload(server)
        self._dir.cleanup()

    def post(self, path: str, **body):
        return self.client.post(f"/api/runs/{RUN_ID}{path}", json=body)

    def test_overview_governance_exports_and_offline_verification(self) -> None:
        overview = self.client.get(f"/api/runs/{RUN_ID}/assurance").json()
        self.assertEqual(overview["engagement"]["engagement_id"], "ENG-2026-SYN-014")
        self.assertEqual(self.post("/assurance/signoff", section="A", role="PREPARER").status_code, 422)
        self.assertEqual(self.post("/assurance/signoff", section="A", role="PREPARER", actor="Asha Rao").status_code, 200)
        sample = overview["sampling"]["plan"]["sample"][0]
        self.assertEqual(self.post("/assurance/vouch", result_id=sample["result_id"],
                                   vouched_inr=str(sample["arithmetic_paise"] / 100), actor="Asha Rao").status_code, 200)
        state = self.client.get(f"/api/runs/{RUN_ID}/assurance").json()["state"]
        self.assertEqual(state["signoffs_done"], 1)
        verify = self.client.get(f"/api/runs/{RUN_ID}/ledger/verify").json()
        self.assertTrue(verify["chain"]["ok"])
        self.assertEqual(verify["chain"]["events"], 2)
        self.assertEqual(self.client.get(f"/api/runs/{RUN_ID}/seal/proof/nope").status_code, 404)
        what_if = self.client.get(f"/api/runs/{RUN_ID}/assurance/what-if?overall_pct=1").json()
        self.assertAlmostEqual(what_if["overall_paise"] * 2, overview["materiality"]["overall_paise"], delta=1)
        for path in ("export/workpaper.xlsx", "export/report.pdf"):
            self.assertEqual(self.client.get(f"/api/runs/{RUN_ID}/{path}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/compare?base={RUN_ID}&target={RUN_ID}").status_code, 422)

        archive = self.client.get(f"/api/runs/{RUN_ID}/proof.zip").content
        names = zipfile.ZipFile(io.BytesIO(archive)).namelist()
        self.assertTrue({"seal.json", "ledger.json", "assurance.json", "VERIFY.md"} <= set(names))
        from verify_seal import _from_zip, verify

        pack = Path(self._dir.name) / "proof.zip"
        pack.write_bytes(archive)
        self.assertTrue(verify(*_from_zip(pack))["ok"])
        package, stated, ledger = _from_zip(pack)
        package["evidence"][0]["raw_value"] = "tampered"
        self.assertFalse(verify(package, stated, ledger)["ok"])
        package, stated, ledger = _from_zip(pack)
        ledger[0]["actor"] = "Mallory"
        self.assertEqual(verify(package, stated, ledger)["chain"]["code"], "ENTRY_TAMPERED")

    def test_archived_file_refuses_writes_with_409(self) -> None:
        for code in [s["code"] for s in CONFIG["sections"]]:
            self.post("/assurance/signoff", section=code, role="PREPARER", actor="Asha Rao")
            self.post("/assurance/signoff", section=code, role="REVIEWER", actor="Vikram Shah")
        for finding in PACKAGE["findings"]:
            response = self.client.post(f"/api/runs/{RUN_ID}/findings/{finding['finding_id']}/decision",
                                        json={"decision": "CONFIRMED", "reason": "Agreed.", "actor": "Vikram Shah"})
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.post("/assurance/signoff", section="ENGAGEMENT", role="PARTNER", actor="Meera Nair").status_code, 200)
        self.assertEqual(self.post("/assurance/notes", target="A", text="late", actor="Vikram Shah").status_code, 409)
        late = self.client.post(f"/api/runs/{RUN_ID}/findings/{PACKAGE['findings'][0]['finding_id']}/decision",
                                json={"decision": "DISMISSED", "reason": "late"})
        self.assertEqual(late.status_code, 409)
        report = self.client.get(f"/api/runs/{RUN_ID}/assurance").json()
        self.assertEqual(report["state"]["status"], "ARCHIVED")
        self.assertTrue(json.dumps(report))


if __name__ == "__main__":
    unittest.main()
