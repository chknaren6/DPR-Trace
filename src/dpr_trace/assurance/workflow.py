"""Maker-checker workflow over the hash-chained governance ledger.

Every engagement action is one append-only, hash-chained ledger entry:
sign-offs, review notes (raise → respond → clear), management responses
and sample vouching results. State is *derived* by replaying the chain —
there is no mutable status table to tamper with.

Quality rules enforced here (ISA 220 / ISQM 1 analogues):

- segregation of duties — a section's reviewer cannot be its preparer,
  and the engagement partner cannot have prepared any section;
- a reviewer cannot sign a section while it has open review notes;
- partner sign-off needs every section prepared and reviewed, zero open
  review notes and a recorded disposition on every finding;
- partner sign-off archives the file (ISA 230 assembly): every later
  write — including finding decisions — is rejected.

Identity is self-asserted in this prototype (a name typed in the
console); a production deployment would bind actors to SSO identities.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from dpr_trace.storage import (
    FileLockedError,
    append_governance_event,
    governance_genesis,
    initialize_database,
    run_is_locked,
    transaction,
)

ROLES = ("PREPARER", "REVIEWER", "PARTNER")
ENGAGEMENT = "ENGAGEMENT"
DISPOSED = ("CONFIRMED", "DISMISSED", "ESCALATED")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _load(connection, run_id: str) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT * FROM governance_event WHERE run_id = ? ORDER BY seq", (run_id,)
    ).fetchall()
    out = []
    for row in rows:
        record = dict(row)
        record["payload"] = json.loads(record.pop("payload_json"))
        out.append(record)
    return out


def derive_state(events: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    """Replay the chain into sign-offs, notes, responses and vouching."""
    sections = [section["code"] for section in config.get("sections", [])]
    signoffs: dict[str, dict[str, Any]] = defaultdict(dict)
    notes: dict[str, dict[str, Any]] = {}
    responses: dict[str, dict[str, Any]] = {}
    vouching: dict[str, dict[str, Any]] = {}
    decisions = 0
    for event in events:
        kind, payload = event["event_type"], event["payload"]
        stamp = {"actor": event["actor"], "timestamp": event["timestamp"], "seq": event["seq"],
                 "entry_hash": event["entry_hash"]}
        if kind == "SIGNOFF":
            signoffs[event["subject"]].setdefault(event["role"], {**stamp, "comment": payload.get("comment")})
        elif kind == "NOTE_RAISED":
            notes[payload["note_id"]] = {
                "note_id": payload["note_id"], "target": event["subject"], "text": payload["text"],
                "raised_by": event["actor"], "raised_at": event["timestamp"], "responses": [],
                "cleared_by": None, "cleared_at": None, "status": "OPEN",
            }
        elif kind == "NOTE_RESPONDED" and payload.get("note_id") in notes:
            note = notes[payload["note_id"]]
            note["responses"].append({"text": payload["text"], **stamp})
            note["status"] = "RESPONDED"
        elif kind == "NOTE_CLEARED" and payload.get("note_id") in notes:
            note = notes[payload["note_id"]]
            note.update(cleared_by=event["actor"], cleared_at=event["timestamp"], status="CLEARED")
        elif kind == "MGMT_RESPONSE":
            responses[event["subject"]] = {**payload, **stamp}
        elif kind == "SAMPLE_RESULT":
            vouching[event["subject"]] = {**payload, **stamp}
        elif kind == "DECISION":
            decisions += 1
    partner = signoffs.get(ENGAGEMENT, {}).get("PARTNER")
    grid = []
    for section in config.get("sections", []):
        state = signoffs.get(section["code"], {})
        open_notes = [n for n in notes.values() if n["target"] == section["code"] and n["status"] != "CLEARED"]
        grid.append({
            "code": section["code"],
            "wp_ref": f"WP-{section['code']}",
            "title": section["title"],
            "standard": section.get("standard"),
            "procedure": section.get("procedure"),
            "rules": section.get("rules", []),
            "preparer": state.get("PREPARER"),
            "reviewer": state.get("REVIEWER"),
            "open_notes": len(open_notes),
        })
    done = sum(1 for row in grid if row["preparer"]) + sum(1 for row in grid if row["reviewer"])
    total = 2 * len(sections) + 1
    open_notes = [n for n in notes.values() if n["status"] != "CLEARED"]
    if partner:
        status = "ARCHIVED"
    elif done == 2 * len(sections) and not open_notes:
        status = "READY_FOR_PARTNER"
    elif done or notes:
        status = "IN_REVIEW"
    else:
        status = "FIELDWORK"
    return {
        "status": status,
        "locked": partner is not None,
        "partner": partner,
        "sections": grid,
        "signoffs_done": done + (1 if partner else 0),
        "signoffs_total": total,
        "notes": sorted(notes.values(), key=lambda n: n["note_id"]),
        "open_notes": len(open_notes),
        "responses": responses,
        "vouching": vouching,
        "decisions_recorded": decisions,
        "events": len(events),
    }


def _write(path: str | Path, run_id: str, seal_root: str, action) -> dict[str, Any]:
    initialize_database(path)
    genesis = governance_genesis(run_id, seal_root)
    with transaction(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        exists = connection.execute("SELECT 1 FROM check_run WHERE run_id = ?", (run_id,)).fetchone()
        if not exists:
            raise ValueError(f"Run not found: {run_id}")
        if run_is_locked(connection, run_id):
            raise FileLockedError(
                "Engagement file is archived (partner sign-off recorded) — no further changes."
            )
        events = _load(connection, run_id)
        return action(connection, events, genesis)


def _same(a: str | None, b: str | None) -> bool:
    return " ".join(str(a or "").casefold().split()) == " ".join(str(b or "").casefold().split())


def sign_off(
    path: str | Path,
    run_id: str,
    seal_root: str,
    config: dict[str, Any],
    *,
    section: str,
    role: str,
    actor: str,
    comment: str | None = None,
) -> dict[str, Any]:
    role = str(role or "").upper()
    section = str(section or "").upper()
    if role not in ROLES:
        raise ValueError(f"Role must be one of {', '.join(ROLES)}")
    codes = [s["code"] for s in config.get("sections", [])]

    def action(connection, events, genesis):
        state = derive_state(events, config)
        by_code = {row["code"]: row for row in state["sections"]}
        if role == "PARTNER":
            if section != ENGAGEMENT:
                raise ValueError("Partner signs the engagement as a whole (section ENGAGEMENT).")
            missing = [f"WP-{row['code']}" for row in state["sections"] if not (row["preparer"] and row["reviewer"])]
            if missing:
                raise ValueError(f"Partner sign-off blocked — sections not prepared and reviewed: {', '.join(missing)}")
            if state["open_notes"]:
                raise ValueError(f"Partner sign-off blocked — {state['open_notes']} review note(s) still open.")
            pending = connection.execute(
                f"""SELECT COUNT(*) FROM finding f JOIN check_run_result r ON r.result_id = f.result_id
                    WHERE r.run_id = ? AND f.review_status NOT IN ({','.join('?' * len(DISPOSED))})""",
                (run_id, *DISPOSED),
            ).fetchone()[0]
            if pending:
                raise ValueError(f"Partner sign-off blocked — {pending} finding(s) have no recorded disposition.")
            preparers = [row["preparer"]["actor"] for row in state["sections"] if row["preparer"]]
            if any(_same(actor, name) for name in preparers):
                raise ValueError("Segregation of duties — the partner cannot have prepared a section.")
        else:
            if section not in codes:
                raise ValueError(f"Unknown workpaper section {section!r}; expected one of {', '.join(codes)}")
            row = by_code[section]
            if role == "PREPARER":
                if row["preparer"]:
                    raise ValueError(f"WP-{section} already prepared by {row['preparer']['actor']}.")
            else:
                if not row["preparer"]:
                    raise ValueError(f"WP-{section} must be signed by a preparer before review.")
                if row["reviewer"]:
                    raise ValueError(f"WP-{section} already reviewed by {row['reviewer']['actor']}.")
                if _same(actor, row["preparer"]["actor"]):
                    raise ValueError("Segregation of duties — the reviewer cannot be the preparer of the same section.")
                if row["open_notes"]:
                    raise ValueError(f"WP-{section} has {row['open_notes']} open review note(s); clear them first.")
        return append_governance_event(
            connection, run_id=run_id, event_type="SIGNOFF", subject=section, actor=actor,
            role=role, payload={"comment": (comment or "").strip() or None,
                                "locks_file": role == "PARTNER"},
            genesis=genesis,
        )

    return _write(path, run_id, seal_root, action)


def raise_note(path, run_id, seal_root, config, *, target: str, text: str, actor: str) -> dict[str, Any]:
    text = str(text or "").strip()
    if not text:
        raise ValueError("A review note needs text.")
    target = str(target or "").strip()
    if not target:
        raise ValueError("A review note needs a target section or finding.")

    codes = {s["code"].upper() for s in config.get("sections", [])} | {ENGAGEMENT}
    subject = target.upper() if target.upper() in codes else target

    def action(connection, events, genesis):
        number = sum(1 for e in events if e["event_type"] == "NOTE_RAISED") + 1
        note_id = f"RN-{number:03d}"
        event = append_governance_event(
            connection, run_id=run_id, event_type="NOTE_RAISED", subject=subject,
            actor=actor, role="REVIEWER", payload={"note_id": note_id, "text": text}, genesis=genesis,
        )
        return {**event, "note_id": note_id}

    return _write(path, run_id, seal_root, action)


def _note(events, config, note_id):
    state = derive_state(events, config)
    note = next((n for n in state["notes"] if n["note_id"] == note_id), None)
    if note is None:
        raise ValueError(f"Review note not found: {note_id}")
    if note["status"] == "CLEARED":
        raise ValueError(f"{note_id} is already cleared.")
    return note


def respond_note(path, run_id, seal_root, config, *, note_id: str, text: str, actor: str) -> dict[str, Any]:
    text = str(text or "").strip()
    if not text:
        raise ValueError("A response needs text.")

    def action(connection, events, genesis):
        note = _note(events, config, note_id)
        return append_governance_event(
            connection, run_id=run_id, event_type="NOTE_RESPONDED", subject=note["target"], actor=actor,
            role="PREPARER", payload={"note_id": note_id, "text": text}, genesis=genesis,
        )

    return _write(path, run_id, seal_root, action)


def clear_note(path, run_id, seal_root, config, *, note_id: str, actor: str) -> dict[str, Any]:
    def action(connection, events, genesis):
        note = _note(events, config, note_id)
        if not _same(actor, note["raised_by"]):
            raise ValueError(f"Only the reviewer who raised {note_id} ({note['raised_by']}) can clear it.")
        return append_governance_event(
            connection, run_id=run_id, event_type="NOTE_CLEARED", subject=note["target"], actor=actor,
            role="REVIEWER", payload={"note_id": note_id}, genesis=genesis,
        )

    return _write(path, run_id, seal_root, action)


def record_management_response(
    path, run_id, seal_root, *, finding_id: str, response: str, owner: str,
    target_date: str | None, actor: str,
) -> dict[str, Any]:
    response = str(response or "").strip()
    if not response:
        raise ValueError("A management response needs text.")
    if target_date and not _DATE.match(str(target_date)):
        raise ValueError("Target date must be YYYY-MM-DD.")

    def action(connection, events, genesis):
        found = connection.execute(
            """SELECT 1 FROM finding f JOIN check_run_result r ON r.result_id = f.result_id
               WHERE f.finding_id = ? AND r.run_id = ?""",
            (finding_id, run_id),
        ).fetchone()
        if not found:
            raise ValueError(f"Finding not in this run: {finding_id}")
        return append_governance_event(
            connection, run_id=run_id, event_type="MGMT_RESPONSE", subject=finding_id, actor=actor,
            role="MANAGEMENT", payload={"response": response, "owner": str(owner or "").strip() or None,
                                        "target_date": target_date or None},
            genesis=genesis,
        )

    return _write(path, run_id, seal_root, action)


def record_vouching(
    path, run_id, seal_root, *, result_id: str, vouched_inr: Any, note: str | None, actor: str,
) -> dict[str, Any]:
    try:
        amount = Decimal(str(vouched_inr).replace(",", "").strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Vouched amount must be a number in rupees.") from exc
    if amount < 0:
        raise ValueError("Vouched amount cannot be negative.")
    paise = int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def action(connection, events, genesis):
        found = connection.execute(
            "SELECT check_id FROM check_run_result WHERE result_id = ? AND run_id = ?",
            (result_id, run_id),
        ).fetchone()
        if not found or found["check_id"] != "R-BOQ-01":
            raise ValueError("Vouching results apply to R-BOQ-01 item results of this run only.")
        return append_governance_event(
            connection, run_id=run_id, event_type="SAMPLE_RESULT", subject=result_id, actor=actor,
            role="PREPARER", payload={"vouched_paise": paise, "note": (note or "").strip() or None},
            genesis=genesis,
        )

    return _write(path, run_id, seal_root, action)
