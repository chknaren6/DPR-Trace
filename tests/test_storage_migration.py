"""Migration coverage for the older PDF-only local evidence ledger."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from dpr_trace.storage import initialize_database


class StorageMigrationTest(unittest.TestCase):
    def test_pdf_only_evidence_migrates_without_losing_linked_rows(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dpr-trace-migration-") as temp:
            path = Path(temp) / "legacy.sqlite"
            connection = sqlite3.connect(path)
            connection.executescript(
                """
                PRAGMA foreign_keys = ON;
                CREATE TABLE source_file (
                    source_file_id TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    file_hash TEXT NOT NULL,
                    page_count INTEGER NOT NULL,
                    file_type TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE evidence (
                    evidence_id TEXT PRIMARY KEY,
                    source_file_id TEXT NOT NULL REFERENCES source_file(source_file_id),
                    page INTEGER NOT NULL CHECK (page >= 1),
                    locator TEXT NOT NULL,
                    bbox_json TEXT,
                    raw_value TEXT NOT NULL,
                    normalized_value TEXT,
                    unit TEXT,
                    extraction_method TEXT NOT NULL,
                    extraction_quality TEXT NOT NULL,
                    quality_reason TEXT NOT NULL,
                    crop_reference TEXT,
                    snippet_text TEXT,
                    evidence_hash TEXT NOT NULL
                );
                CREATE TABLE check_run_result (
                    result_id TEXT PRIMARY KEY
                );
                CREATE TABLE result_evidence (
                    result_id TEXT NOT NULL REFERENCES check_run_result(result_id),
                    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
                    side TEXT NOT NULL,
                    PRIMARY KEY (result_id, evidence_id, side)
                );
                INSERT INTO source_file VALUES ('sf_old', 'old.pdf', 'hash', 1, 'pdf', 'now');
                INSERT INTO evidence VALUES (
                    'ev_old', 'sf_old', 1, 'Table row', NULL, '10+100', '10100', 'm',
                    'PyMuPDF', 'HIGH', 'Digital text', NULL, 'source row', 'evidence-hash'
                );
                INSERT INTO check_run_result VALUES ('result_old');
                INSERT INTO result_evidence VALUES ('result_old', 'ev_old', 'A');
                """
            )
            connection.close()

            initialize_database(path)

            connection = sqlite3.connect(path)
            evidence = connection.execute(
                "SELECT evidence_id, page, raw_value, table_id, worksheet_name FROM evidence"
            ).fetchone()
            links = connection.execute("SELECT COUNT(*) FROM result_evidence").fetchone()[0]
            foreign_key_issues = connection.execute("PRAGMA foreign_key_check").fetchall()
            connection.close()
            self.assertEqual(evidence, ("ev_old", 1, "10+100", None, None))
            self.assertEqual(links, 1)
            self.assertEqual(foreign_key_issues, [])


if __name__ == "__main__":
    unittest.main()
