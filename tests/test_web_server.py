"""Web console API smoke tests against the synthetic validation path."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import fitz
import yaml
from fastapi.testclient import TestClient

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


class WebServerTest(unittest.TestCase):
    def setUp(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        self.left_content = make_schedule(("10+100", "10+200"))
        self.right_content = make_schedule(("10+150", "10+200"))
        self.left_source = inspect_pdf("synthetic-left.pdf", self.left_content)
        self.right_source = inspect_pdf("synthetic-right.pdf", self.right_content)
        self.temp = tempfile.TemporaryDirectory(prefix="dpr-trace-web-")
        root = Path(self.temp.name)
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
                    "file_name": self.left_source.file_name,
                    "sha256": self.left_source.file_hash,
                    "page_count": self.left_source.page_count,
                },
                {
                    "source_id": "synthetic_right",
                    "role": "right",
                    "file_name": self.right_source.file_name,
                    "sha256": self.right_source.file_hash,
                    "page_count": self.right_source.page_count,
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
        self._old_env = os.environ.get("DPR_TRACE_PROJECT")
        self._old_cwd = Path.cwd()
        os.environ["DPR_TRACE_PROJECT"] = str(root)
        os.chdir(root)
        import importlib

        import dpr_trace.server as server

        importlib.reload(server)
        self.server = server
        self.root = root
        self.client = TestClient(server.app)

    def tearDown(self) -> None:
        os.chdir(self._old_cwd)
        if self._old_env is None:
            os.environ.pop("DPR_TRACE_PROJECT", None)
        else:
            os.environ["DPR_TRACE_PROJECT"] = self._old_env
        import importlib

        import dpr_trace.server as server

        importlib.reload(server)
        self.temp.cleanup()

    def test_meta_runs_and_static(self) -> None:
        response = self.client.get("/api/meta")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body["roles"]), 2)
        self.assertIn("sha256", body["roles"][0])
        self.assertEqual(self.client.get("/api/runs").json(), {"runs": []})
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertIn(b"DPR Trace", self.client.get("/").content)
        self.assertEqual(self.client.get("/docs.html").status_code, 200)
        self.assertEqual(self.client.get("/assets/app.js").status_code, 200)

    def test_validate_decision_and_exports(self) -> None:
        files = [
            ("sources", ("synthetic-left.pdf", self.left_content, "application/pdf")),
            ("sources", ("synthetic-right.pdf", self.right_content, "application/pdf")),
        ]
        response = self.client.post("/api/validate", files=files)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        run_id = body["run_id"]
        self.assertTrue(run_id)
        self.assertEqual(body["counts"]["PASS"], 1)
        self.assertEqual(body["counts"]["FINDING"], 1)
        self.assertEqual(len(body["audit"]), 2)

        pkg = self.client.get(f"/api/runs/{run_id}/package").json()
        self.assertEqual(len(pkg["check_results"]), 2)
        stats = self.client.get(f"/api/runs/{run_id}/stats").json()
        self.assertEqual(stats["real_checks"], 2)

        finding = pkg["findings"][0]
        obs = self.client.get(
            f"/api/runs/{run_id}/findings/{finding['finding_id']}/observation"
        ).json()
        self.assertIn("observation_text", obs)

        decision = self.client.post(
            f"/api/runs/{run_id}/findings/{finding['finding_id']}/decision",
            json={"decision": "CONFIRMED", "reason": "Synthetic web decision."},
        )
        self.assertEqual(decision.status_code, 200)
        database = self.root / ".dpr_trace" / "dpr_trace.sqlite"
        with sqlite3.connect(database) as connection:
            count = connection.execute("SELECT COUNT(*) FROM review_event").fetchone()[0]
        self.assertEqual(count, 1)

        bad = self.client.post(
            f"/api/runs/{run_id}/findings/{finding['finding_id']}/decision",
            json={"decision": "CONFIRMED", "reason": ""},
        )
        self.assertEqual(bad.status_code, 422)

        self.assertEqual(
            self.client.get(f"/api/runs/{run_id}/export.pdf").status_code, 200
        )
        self.assertEqual(
            self.client.get(f"/api/runs/{run_id}/proof.zip").status_code, 200
        )
        portfolio = self.client.get("/api/portfolio")
        self.assertEqual(portfolio.status_code, 200)
        self.assertIn("rows", portfolio.json())

    def test_missing_roles_block_run(self) -> None:
        files = [
            ("sources", ("synthetic-left.pdf", self.left_content, "application/pdf")),
        ]
        response = self.client.post("/api/validate", files=files)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsNone(body["run_id"])
        self.assertEqual(body["missing_roles"], ["right"])

    def test_unknown_bytes_rejected(self) -> None:
        mystery = make_schedule(("1+000",))
        files = [
            ("sources", ("mystery.pdf", mystery, "application/pdf")),
        ]
        response = self.client.post("/api/validate", files=files)
        body = response.json()
        self.assertIsNone(body["run_id"])
        self.assertEqual(body["rejected"], ["mystery.pdf"])
        self.assertIn("outside configured source set", body["audit"][0]["status"])


if __name__ == "__main__":
    unittest.main()
