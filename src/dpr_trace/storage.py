"""SQLite persistence for source provenance, results and review history."""

import sqlite3
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from dpr_trace.models import ReviewStatus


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
    crop_reference TEXT,
    snippet_text TEXT,
    evidence_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS check_run (
    run_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    app_version TEXT NOT NULL,
    rule_pack_version TEXT NOT NULL,
    severity_policy_version TEXT NOT NULL DEFAULT 'severity-policy-v1.0',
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
    match_status TEXT,
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL,
    not_assessed_reason TEXT,
    verdict_status TEXT,
    verdict_abstention_reason TEXT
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
CREATE INDEX IF NOT EXISTS idx_check_run_timestamp ON check_run(timestamp DESC);

CREATE TRIGGER IF NOT EXISTS review_event_no_update
BEFORE UPDATE ON review_event
BEGIN
    SELECT RAISE(ABORT, 'review_event is append-only');
END;

CREATE TRIGGER IF NOT EXISTS review_event_no_delete
BEFORE DELETE ON review_event
BEGIN
    SELECT RAISE(ABORT, 'review_event is append-only');
END;
"""


def initialize_database(path: str | Path) -> None:
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path)
    try:
        with connection:
            connection.executescript(SCHEMA)
            _ensure_column(connection, "evidence", "crop_reference", "TEXT")
            _ensure_column(connection, "evidence", "snippet_text", "TEXT")
            _ensure_column(connection, "check_run_result", "match_status", "TEXT")
            _ensure_column(connection, "check_run_result", "verdict_status", "TEXT")
            _ensure_column(connection, "check_run_result", "verdict_abstention_reason", "TEXT")
            _ensure_column(
                connection,
                "check_run",
                "severity_policy_version",
                "TEXT NOT NULL DEFAULT 'severity-policy-v1.0'",
            )
    finally:
        connection.close()


def connect(path: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def transaction(path: str | Path) -> Iterator[sqlite3.Connection]:
    connection = connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _ensure_column(
    connection: sqlite3.Connection,
    table: str,
    column: str,
    declaration: str,
) -> None:
    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def save_validation_bundle(path: str | Path, bundle: Any) -> None:
    """Persist one run and its cited records atomically; source bytes are not copied."""
    initialize_database(path)
    with transaction(path) as connection:
        run = bundle.run
        connection.execute(
            """INSERT INTO check_run
               (run_id, timestamp, app_version, rule_pack_version,
                severity_policy_version, project_reference)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                run.run_id,
                run.timestamp,
                run.app_version,
                run.rule_pack_version,
                run.severity_policy_version,
                run.project_reference,
            ),
        )
        for source in bundle.source_files:
            connection.execute(
                """INSERT OR IGNORE INTO source_file
                   (source_file_id, file_name, file_hash, page_count, file_type, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    source.source_file_id,
                    source.file_name,
                    source.file_hash,
                    source.page_count,
                    source.file_type,
                    run.timestamp,
                ),
            )
            connection.execute(
                "INSERT INTO check_run_source (run_id, source_file_id) VALUES (?, ?)",
                (run.run_id, source.source_file_id),
            )

        evidence_by_id = {item.evidence_id: item for item in bundle.evidence}
        for evidence in bundle.evidence:
            bbox_json = json.dumps(evidence.bbox) if evidence.bbox is not None else None
            connection.execute(
                """INSERT OR IGNORE INTO evidence
                   (evidence_id, source_file_id, page, locator, bbox_json, raw_value,
                    normalized_value, unit, extraction_method, extraction_quality,
                    quality_reason, crop_reference, snippet_text, evidence_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    evidence.evidence_id,
                    evidence.source_file_id,
                    evidence.page,
                    evidence.locator,
                    bbox_json,
                    evidence.raw_value,
                    str(evidence.normalized_value)
                    if evidence.normalized_value is not None
                    else None,
                    evidence.unit,
                    evidence.extraction_method,
                    evidence.extraction_quality.value,
                    evidence.extraction_quality_reason,
                    evidence.crop_reference,
                    evidence.snippet_text,
                    evidence.evidence_hash,
                ),
            )

        for result in bundle.results:
            connection.execute(
                """INSERT INTO check_run_result
                   (result_id, run_id, check_id, rule_id, rule_version, outcome,
                    match_status, summary, details_json, not_assessed_reason,
                    verdict_status, verdict_abstention_reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    result.result_id,
                    result.run_id,
                    result.check_id,
                    result.rule_id,
                    result.rule_version,
                    result.outcome.value,
                    result.match_status.value if result.match_status else None,
                    result.summary,
                    json.dumps(result.details, ensure_ascii=False),
                    result.not_assessed_reason,
                    result.verdict_status,
                    result.verdict_abstention_reason,
                ),
            )
            for index, evidence_id in enumerate(result.evidence_ids):
                if evidence_id not in evidence_by_id:
                    continue
                side = "A" if index == 0 else "B" if index == 1 else f"E{index + 1}"
                connection.execute(
                    """INSERT INTO result_evidence (result_id, evidence_id, side)
                       VALUES (?, ?, ?)""",
                    (result.result_id, evidence_id, side),
                )

        result_by_id = {result.result_id: result for result in bundle.results}
        for finding in bundle.findings:
            result = result_by_id[finding.result_id]
            connection.execute(
                """INSERT INTO finding
                   (finding_id, result_id, match_status, match_basis_json, impact_type,
                    severity, suggested_action, review_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    finding.finding_id,
                    finding.result_id,
                    result.match_status.value if result.match_status else None,
                    json.dumps(finding.match_basis, ensure_ascii=False),
                    finding.impact_type,
                    finding.severity,
                    finding.suggested_action,
                    finding.review_status.value,
                ),
            )


def record_review_decision(
    path: str | Path,
    finding_id: str,
    decision: ReviewStatus,
    reason: str,
    actor_label: str = "Prototype demo reviewer",
) -> str:
    """Append a review event and update the finding's current state atomically."""
    allowed = {ReviewStatus.CONFIRMED, ReviewStatus.DISMISSED, ReviewStatus.ESCALATED}
    if decision not in allowed:
        raise ValueError("Review decisions must be CONFIRMED, DISMISSED or ESCALATED")
    if not reason.strip():
        raise ValueError("A short review reason is required")
    event_id = f"event_{uuid4().hex}"
    timestamp = datetime.now(timezone.utc).isoformat()
    with transaction(path) as connection:
        cursor = connection.execute(
            "UPDATE finding SET review_status = ? WHERE finding_id = ?",
            (decision.value, finding_id),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"Finding not found: {finding_id}")
        connection.execute(
            """INSERT INTO review_event
               (event_id, finding_id, decision, reason, actor_label, timestamp)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (event_id, finding_id, decision.value, reason.strip(), actor_label, timestamp),
        )
    return event_id


def load_review_package(path: str | Path, run_id: str) -> dict[str, Any]:
    """Read all records for a run into the portable, self-contained package shape."""
    from dpr_trace.export import build_review_package

    with transaction(path) as connection:
        run_row = connection.execute(
            "SELECT * FROM check_run WHERE run_id = ?", (run_id,)
        ).fetchone()
        if run_row is None:
            raise ValueError(f"Run not found: {run_id}")
        run = dict(run_row)
        source_rows = connection.execute(
            """SELECT sf.* FROM source_file sf
               JOIN check_run_source crs ON crs.source_file_id = sf.source_file_id
               WHERE crs.run_id = ? ORDER BY sf.file_name""",
            (run_id,),
        ).fetchall()
        source_files = [dict(row) for row in source_rows]
        result_rows = connection.execute(
            "SELECT * FROM check_run_result WHERE run_id = ? ORDER BY result_id", (run_id,)
        ).fetchall()
        results = []
        evidence_ids: set[str] = set()
        for result_row in result_rows:
            result = dict(result_row)
            result["details"] = json.loads(result.pop("details_json"))
            linked = connection.execute(
                """SELECT evidence_id, side FROM result_evidence
                   WHERE result_id = ? ORDER BY side""",
                (result["result_id"],),
            ).fetchall()
            result["evidence_refs"] = [
                {"side": row["side"], "evidence_id": row["evidence_id"]}
                for row in linked
            ]
            result["evidence_ids"] = [row["evidence_id"] for row in linked]
            evidence_ids.update(result["evidence_ids"])
            results.append(result)
        result_by_id = {result["result_id"]: result for result in results}

        finding_rows = connection.execute(
            """SELECT f.* FROM finding f JOIN check_run_result r ON r.result_id = f.result_id
               WHERE r.run_id = ? ORDER BY f.finding_id""",
            (run_id,),
        ).fetchall()
        findings = []
        finding_ids = []
        for finding_row in finding_rows:
            finding = dict(finding_row)
            finding["match_basis"] = json.loads(finding.pop("match_basis_json"))
            result = result_by_id[finding["result_id"]]
            finding["run_id"] = run_id
            finding["rule_id"] = result["rule_id"]
            finding["rule_version"] = result["rule_version"]
            finding["evidence_ids"] = list(result["evidence_ids"])
            finding["evidence_refs"] = list(result["evidence_refs"])
            finding["comparison_or_calculation"] = result["details"]
            findings.append(finding)
            finding_ids.append(finding["finding_id"])

        evidence = []
        for evidence_id in sorted(evidence_ids):
            row = connection.execute(
                "SELECT * FROM evidence WHERE evidence_id = ?", (evidence_id,)
            ).fetchone()
            if row is None:
                continue
            record = dict(row)
            record["bbox"] = json.loads(record.pop("bbox_json")) if record["bbox_json"] else None
            if record.get("normalized_value") is not None and record.get("unit") == "m":
                try:
                    record["normalized_value"] = int(record["normalized_value"])
                except (TypeError, ValueError):
                    pass
            evidence.append(record)

        review_events = []
        if finding_ids:
            placeholders = ",".join("?" for _ in finding_ids)
            rows = connection.execute(
                f"SELECT * FROM review_event WHERE finding_id IN ({placeholders}) ORDER BY timestamp",
                finding_ids,
            ).fetchall()
            review_events = [dict(row) for row in rows]

    run["source_file_ids"] = [source["source_file_id"] for source in source_files]
    project_reference = run.get("project_reference")
    return build_review_package(
        project_reference=project_reference,
        run=run,
        source_files=source_files,
        results=results,
        findings=findings,
        evidence=evidence,
        review_events=review_events,
    )


def list_recent_runs(path: str | Path, limit: int = 10) -> list[dict[str, Any]]:
    """List local run metadata for a returning reviewer without loading source files."""
    database_path = Path(path)
    if not database_path.exists():
        return []
    initialize_database(database_path)
    safe_limit = max(1, min(int(limit), 100))
    with transaction(database_path) as connection:
        rows = connection.execute(
            """SELECT r.run_id, r.timestamp, r.project_reference, r.rule_pack_version,
                      r.severity_policy_version, COUNT(x.result_id) AS result_count
               FROM check_run r
               LEFT JOIN check_run_result x ON x.run_id = r.run_id
               GROUP BY r.run_id
               ORDER BY r.timestamp DESC
               LIMIT ?""",
            (safe_limit,),
        ).fetchall()
        return [dict(row) for row in rows]
