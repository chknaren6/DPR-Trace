"""SQLite persistence for source provenance, results and review history."""

import sqlite3
from pathlib import Path


SCHEMA = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS source_file (
    source_file_id TEXT PRIMARY KEY,
    file_name TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    page_count INTEGER NOT NULL CHECK (page_count >= 0),
    file_type TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(file_hash)
);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id TEXT PRIMARY KEY,
    source_file_id TEXT NOT NULL REFERENCES source_file(source_file_id),
    page INTEGER NOT NULL CHECK (page >= 1),
    locator TEXT NOT NULL,
    bbox_json TEXT,
    raw_value TEXT NOT NULL,
    normalized_value TEXT,
    unit TEXT,
    extraction_method TEXT NOT NULL,
    extraction_quality TEXT NOT NULL CHECK (extraction_quality IN ('HIGH','MEDIUM','LOW')),
    quality_reason TEXT NOT NULL,
    evidence_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS check_run (
    run_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    app_version TEXT NOT NULL,
    rule_pack_version TEXT NOT NULL,
    project_reference TEXT
);

CREATE TABLE IF NOT EXISTS check_run_source (
    run_id TEXT NOT NULL REFERENCES check_run(run_id),
    source_file_id TEXT NOT NULL REFERENCES source_file(source_file_id),
    PRIMARY KEY (run_id, source_file_id)
);

CREATE TABLE IF NOT EXISTS check_run_result (
    result_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES check_run(run_id),
    check_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('PASS','FINDING','NOT_ASSESSED')),
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL,
    not_assessed_reason TEXT
);

CREATE TABLE IF NOT EXISTS result_evidence (
    result_id TEXT NOT NULL REFERENCES check_run_result(result_id),
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    side TEXT NOT NULL,
    PRIMARY KEY (result_id, evidence_id, side)
);

CREATE TABLE IF NOT EXISTS finding (
    finding_id TEXT PRIMARY KEY,
    result_id TEXT NOT NULL UNIQUE REFERENCES check_run_result(result_id),
    match_status TEXT,
    match_basis_json TEXT NOT NULL,
    impact_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    suggested_action TEXT NOT NULL,
    review_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_event (
    event_id TEXT PRIMARY KEY,
    finding_id TEXT NOT NULL REFERENCES finding(finding_id),
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    actor_label TEXT NOT NULL,
    timestamp TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_evidence_source_page ON evidence(source_file_id, page);
CREATE INDEX IF NOT EXISTS idx_evidence_normalized ON evidence(normalized_value);
CREATE INDEX IF NOT EXISTS idx_finding_rule_status ON finding(review_status, finding_id);
"""


def initialize_database(path: str | Path) -> None:
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database_path) as connection:
        connection.executescript(SCHEMA)


def connect(path: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection
