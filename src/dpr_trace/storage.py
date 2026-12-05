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
    page INTEGER NOT NULL CHECK (page >= 0),
    locator TEXT NOT NULL,
    table_id TEXT,
    row_id TEXT,
    bbox_json TEXT,
    row_bbox_json TEXT,
    worksheet_name TEXT,
    cell_ref TEXT,
    formula_text TEXT,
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
    severity_policy_version TEXT NOT NULL DEFAULT 'severity-policy-prototype-v1.0',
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
    timestamp TEXT NOT NULL,
    supersedes_event_id TEXT REFERENCES review_event(event_id)
);

CREATE INDEX IF NOT EXISTS idx_evidence_source_page ON evidence(source_file_id, page);
CREATE INDEX IF NOT EXISTS idx_evidence_normalized ON evidence(normalized_value);
CREATE INDEX IF NOT EXISTS idx_finding_rule_status ON finding(review_status, finding_id);
CREATE INDEX IF NOT EXISTS idx_review_event_finding_time ON review_event(finding_id, timestamp);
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
            _migrate_evidence_page_zero(connection)
            _ensure_column(connection, "evidence", "crop_reference", "TEXT")
            _ensure_column(connection, "evidence", "snippet_text", "TEXT")
            _ensure_column(connection, "evidence", "table_id", "TEXT")
            _ensure_column(connection, "evidence", "row_id", "TEXT")
            _ensure_column(connection, "evidence", "row_bbox_json", "TEXT")
            _ensure_column(connection, "evidence", "worksheet_name", "TEXT")
            _ensure_column(connection, "evidence", "cell_ref", "TEXT")
            _ensure_column(connection, "evidence", "formula_text", "TEXT")
            _ensure_column(connection, "check_run_result", "match_status", "TEXT")
            _ensure_column(connection, "check_run_result", "verdict_status", "TEXT")
            _ensure_column(connection, "check_run_result", "verdict_abstention_reason", "TEXT")
            _ensure_column(
                connection,
                "check_run",
                "severity_policy_version",
                "TEXT NOT NULL DEFAULT 'severity-policy-prototype-v1.0'",
            )
            _ensure_column(connection, "check_run", "profile_json", "TEXT")
            _ensure_column(connection, "review_event", "supersedes_event_id", "TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_evidence_source_page ON evidence(source_file_id, page)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_evidence_normalized ON evidence(normalized_value)"
            )
            _ensure_fts(connection)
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


def _migrate_evidence_page_zero(connection: sqlite3.Connection) -> None:
    """Rebuild earlier evidence tables so workbook evidence can use page=0."""
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='evidence'"
    ).fetchone()
    if row is None or "page >= 1" not in str(row[0]):
        return
    old_columns = {
        item[1] for item in connection.execute("PRAGMA table_info(evidence)").fetchall()
    }
    retained_columns = (
        "evidence_id", "source_file_id", "page", "locator", "table_id", "row_id",
        "bbox_json", "row_bbox_json", "worksheet_name", "cell_ref", "formula_text",
        "raw_value", "normalized_value", "unit", "extraction_method",
        "extraction_quality", "quality_reason", "crop_reference", "snippet_text",
        "evidence_hash",
    )
    projection = ", ".join(
        column if column in old_columns else "NULL"
        for column in retained_columns
    )
    connection.execute("PRAGMA foreign_keys = OFF")
    connection.executescript(
        f"""
        BEGIN IMMEDIATE;
        ALTER TABLE result_evidence RENAME TO result_evidence_before_sheet_locations;
        ALTER TABLE evidence RENAME TO evidence_before_sheet_locations;
        CREATE TABLE evidence (
            evidence_id TEXT PRIMARY KEY,
            source_file_id TEXT NOT NULL REFERENCES source_file(source_file_id),
            page INTEGER NOT NULL CHECK (page >= 0),
            locator TEXT NOT NULL,
            table_id TEXT,
            row_id TEXT,
            bbox_json TEXT,
            row_bbox_json TEXT,
            worksheet_name TEXT,
            cell_ref TEXT,
            formula_text TEXT,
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
        INSERT INTO evidence (
            evidence_id, source_file_id, page, locator, table_id, row_id,
            bbox_json, row_bbox_json, worksheet_name, cell_ref, formula_text,
            raw_value, normalized_value, unit, extraction_method,
            extraction_quality, quality_reason, crop_reference, snippet_text, evidence_hash
        )
        SELECT {projection}
        FROM evidence_before_sheet_locations;
        CREATE TABLE result_evidence (
            result_id TEXT NOT NULL REFERENCES check_run_result(result_id),
            evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
            side TEXT NOT NULL,
            PRIMARY KEY (result_id, evidence_id, side)
        );
        INSERT INTO result_evidence (result_id, evidence_id, side)
        SELECT result_id, evidence_id, side FROM result_evidence_before_sheet_locations;
        DROP TABLE result_evidence_before_sheet_locations;
        DROP TABLE evidence_before_sheet_locations;
        COMMIT;
        """
    )
    connection.execute("PRAGMA foreign_keys = ON")


def _ensure_fts(connection: sqlite3.Connection) -> None:
    """Enable FTS5 when available; evidence search has a LIKE fallback."""
    try:
        connection.execute(
            """CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts USING fts5(
                evidence_id UNINDEXED, raw_value, snippet_text, locator,
                tokenize='unicode61'
            )"""
        )
        connection.execute(
            """INSERT INTO evidence_fts (evidence_id, raw_value, snippet_text, locator)
               SELECT e.evidence_id, e.raw_value, COALESCE(e.snippet_text, ''), e.locator
               FROM evidence e
               WHERE NOT EXISTS (
                   SELECT 1 FROM evidence_fts f WHERE f.evidence_id = e.evidence_id
               )"""
        )
    except sqlite3.OperationalError:
        # FTS is a convenience for the workbench; it is not in the validation path.
        return


def save_validation_bundle(path: str | Path, bundle: Any) -> None:
    """Persist one run and its cited records atomically; source bytes are not copied."""
    initialize_database(path)
    with transaction(path) as connection:
        run = bundle.run
        connection.execute(
            """INSERT INTO check_run
               (run_id, timestamp, app_version, rule_pack_version,
                severity_policy_version, project_reference, profile_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                run.run_id,
                run.timestamp,
                run.app_version,
                run.rule_pack_version,
                run.severity_policy_version,
                run.project_reference,
                json.dumps(getattr(run, "profile", {}) or {}),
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
            row_bbox_json = json.dumps(evidence.row_bbox) if evidence.row_bbox is not None else None
            connection.execute(
                """INSERT OR IGNORE INTO evidence
                   (evidence_id, source_file_id, page, locator, table_id, row_id,
                    bbox_json, row_bbox_json, worksheet_name, cell_ref, formula_text, raw_value,
                    normalized_value, unit, extraction_method, extraction_quality,
                    quality_reason, crop_reference, snippet_text, evidence_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    evidence.evidence_id,
                    evidence.source_file_id,
                    evidence.page,
                    evidence.locator,
                    evidence.table_id,
                    evidence.row_id,
                    bbox_json,
                    row_bbox_json,
                    evidence.worksheet_name,
                    evidence.cell_ref,
                    evidence.formula_text,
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
            try:
                connection.execute(
                    "DELETE FROM evidence_fts WHERE evidence_id = ?",
                    (evidence.evidence_id,),
                )
                connection.execute(
                    """INSERT INTO evidence_fts
                       (evidence_id, raw_value, snippet_text, locator)
                       VALUES (?, ?, ?, ?)""",
                    (
                        evidence.evidence_id,
                        evidence.raw_value,
                        evidence.snippet_text or "",
                        evidence.locator,
                    ),
                )
            except sqlite3.OperationalError:
                # The core ledger and validation do not require FTS5.
                pass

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
    supersedes_event_id: str | None = None,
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
        if supersedes_event_id:
            previous = connection.execute(
                "SELECT finding_id FROM review_event WHERE event_id = ?",
                (supersedes_event_id,),
            ).fetchone()
            if previous is None or previous["finding_id"] != finding_id:
                raise ValueError("The superseded review event must belong to this finding")
        cursor = connection.execute(
            "UPDATE finding SET review_status = ? WHERE finding_id = ?",
            (decision.value, finding_id),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"Finding not found: {finding_id}")
        connection.execute(
            """INSERT INTO review_event
               (event_id, finding_id, decision, reason, actor_label, timestamp,
                supersedes_event_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                event_id, finding_id, decision.value, reason.strip(), actor_label,
                timestamp, supersedes_event_id,
            ),
        )
    return event_id


def search_evidence(
    path: str | Path,
    query: str,
    limit: int = 100,
    run_id: str | None = None,
) -> list[dict[str, Any]]:
    """Search extracted evidence; FTS5 is an optional read aid, never a rule input."""
    needle = query.strip()
    if not needle:
        return []
    safe_limit = max(1, min(int(limit), 500))
    initialize_database(path)
    with transaction(path) as connection:
        try:
            phrase = '"' + needle.replace('"', '""') + '"'
            run_filter = ""
            parameters: list[Any] = []
            if run_id:
                run_filter = (
                    " JOIN result_evidence re ON re.evidence_id = e.evidence_id"
                    " JOIN check_run_result cr ON cr.result_id = re.result_id"
                    " AND cr.run_id = ?"
                )
                parameters.append(run_id)
            parameters.extend((phrase, safe_limit))
            rows = connection.execute(
                """SELECT DISTINCT e.* FROM evidence_fts f
                   JOIN evidence e ON e.evidence_id = f.evidence_id"""
                + run_filter
                + " WHERE evidence_fts MATCH ? LIMIT ?",
                parameters,
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if not rows:
            pattern = f"%{needle}%"
            run_filter = ""
            parameters = [pattern, pattern, pattern]
            if run_id:
                run_filter = (
                    " AND e.evidence_id IN ("
                    "SELECT re.evidence_id FROM result_evidence re"
                    " JOIN check_run_result cr ON cr.result_id = re.result_id"
                    " WHERE cr.run_id = ?)"
                )
                parameters.append(run_id)
            parameters.append(safe_limit)
            rows = connection.execute(
                """SELECT e.* FROM evidence e
                   WHERE (raw_value LIKE ? OR snippet_text LIKE ? OR locator LIKE ?)"""
                + run_filter
                + " ORDER BY source_file_id, page LIMIT ?",
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]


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
        run["profile"] = json.loads(run.pop("profile_json") or "{}")
        source_rows = connection.execute(
            """SELECT sf.* FROM source_file sf
               JOIN check_run_source crs ON crs.source_file_id = sf.source_file_id
               WHERE crs.run_id = ? ORDER BY sf.file_name""",
            (run_id,),
        ).fetchall()
        source_files = [dict(row) for row in source_rows]
        result_rows = connection.execute(
            # Preserve validation order: configured comparisons, their source row
            # order, optional workbook rows, then coverage-only checks.
            "SELECT * FROM check_run_result WHERE run_id = ? ORDER BY rowid", (run_id,)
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
               WHERE r.run_id = ? ORDER BY r.rowid""",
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
            record["row_bbox"] = (
                json.loads(record.pop("row_bbox_json")) if record["row_bbox_json"] else None
            )
            record.pop("bbox_json", None)
            record.pop("row_bbox_json", None)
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
                f"SELECT * FROM review_event WHERE finding_id IN ({placeholders}) ORDER BY timestamp, event_id",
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
