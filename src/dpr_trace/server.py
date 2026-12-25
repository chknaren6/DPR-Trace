"""FastAPI backend for the DPR-Trace web console.

Thin transport layer only: every number, finding and citation is computed
by the same deterministic pipeline the Streamlit workbench uses. This
module adds no validation logic of its own — it loads configuration,
calls the engine and serialises the run ledger.

Run:  uvicorn dpr_trace.server:app --port 8000
"""

# ruff: noqa: E402 — .env must load before project paths and LLM keys resolve.

from __future__ import annotations

from dpr_trace.env import load_env

load_env()  # .env can supply DPR_TRACE_PROJECT + LLM keys — first, always

import base64
import json
import os
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

import fitz
from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from dpr_trace.adapters.drawing_scan import scan_drawing_page
from dpr_trace.assurance import workflow
from dpr_trace.assurance.cockpit import build_assurance, build_sampling
from dpr_trace.assurance.engagement import load_engagement_config
from dpr_trace.assurance.materiality import compute_materiality
from dpr_trace.assurance.report import render_factual_findings_pdf
from dpr_trace.assurance.rollforward import compare_runs
from dpr_trace.assurance.seal import content_seal, inclusion_proof
from dpr_trace.assurance.workpaper import build_workpaper
from dpr_trace.configuration import (
    load_boq_rule,
    load_validation_configuration,
    validate_boq_rule,
)
from dpr_trace.copilot import answer_question
from dpr_trace.deviation import analyze_deviation
from dpr_trace.env import llm_status
from dpr_trace.export import build_proof_pack, render_review_pdf
from dpr_trace.extractors.pdf import (
    inspect_pdf,
    render_evidence_crop,
    render_page,
)
from dpr_trace.llm import narrator
from dpr_trace.models import Evidence, ExtractionQuality, ReviewStatus
from dpr_trace.observations import draft_observation
from dpr_trace.provenance import source_file_from_bytes
from dpr_trace.reconciliation import absence_proof, build_reconciliation
from dpr_trace.stats import run_stats
from dpr_trace.storage import (
    FileLockedError,
    list_governance_events,
    list_recent_runs,
    load_review_package,
    record_review_decision,
    save_validation_bundle,
    search_evidence,
    verify_governance_chain,
)
from dpr_trace.validation import run_configured_validation

PROJECT_DIR = Path(os.environ.get("DPR_TRACE_PROJECT", ".")).resolve()
DATABASE_PATH = PROJECT_DIR / ".dpr_trace" / "dpr_trace.sqlite"
SOURCE_MANIFEST_PATH = PROJECT_DIR / "data" / "manifest.json"
SCOPE_MANIFEST_PATH = PROJECT_DIR / "config" / "scope_manifest.yaml"
RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-ch-01.yaml"
BOQ_RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-boq-01.yaml"
SPAN_RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-st-01.yaml"
COVERAGE_RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-cov-01.yaml"
PRESENCE_RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-pr-01.yaml"
COUNT_RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-cnt-01.yaml"
SPEC_RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-code-01.yaml"
BOQ_INTEGRITY_RULE_PACK_PATH = PROJECT_DIR / "config" / "rules" / "r-boq-02.yaml"
ENGAGEMENT_CONFIG_PATH = PROJECT_DIR / "config" / "engagement.yaml"
WEB_DIR = Path(__file__).resolve().parent / "web"

app = FastAPI(title="DPR Trace Console", docs_url=None, redoc_url=None)

_PACKAGE_CACHE: dict[str, dict] = {}
_UPLOADED_CONTENT: dict[str, bytes] = {}
_SOURCE_PATH_CACHE: dict[str, Path | None] = {}
_NARRATION_CACHE: dict[tuple[str, str], dict] = {}
_ASSURANCE_CACHE: dict[str, dict] = {}


def _json(payload: Any) -> JSONResponse:
    return JSONResponse(json.loads(json.dumps(payload, default=str)))


@lru_cache(maxsize=1)
def _configs() -> dict[str, Any]:
    """Load the project's manifests and rule packs once per process."""
    source_manifest, scope_manifest, rule_config = load_validation_configuration(
        SOURCE_MANIFEST_PATH, SCOPE_MANIFEST_PATH, RULE_PACK_PATH
    )
    configs: dict[str, Any] = {
        "source_manifest": source_manifest,
        "scope_manifest": scope_manifest,
        "rule_config": rule_config,
        "boq_rule_config": None,
        "span_rule_config": None,
        "coverage_rule_config": None,
        "presence_rule_config": None,
        "count_rule_config": None,
        "spec_rule_config": None,
    }
    if scope_manifest.get("boq_check"):
        configs["boq_rule_config"] = load_boq_rule(BOQ_RULE_PACK_PATH)
        validate_boq_rule(configs["boq_rule_config"], scope_manifest)
    if any(
        item.get("span_check") for item in scope_manifest.get("comparisons", [])
    ):
        configs["span_rule_config"] = load_boq_rule(SPAN_RULE_PACK_PATH)
    if scope_manifest.get("coverage_check"):
        configs["coverage_rule_config"] = load_boq_rule(COVERAGE_RULE_PACK_PATH)
    if any(
        item.get("check_type") == "presence"
        for item in scope_manifest.get("comparisons", [])
    ):
        configs["presence_rule_config"] = load_boq_rule(PRESENCE_RULE_PACK_PATH)
    if scope_manifest.get("declared_count_checks"):
        configs["count_rule_config"] = load_boq_rule(COUNT_RULE_PACK_PATH)
    if scope_manifest.get("spec_checks"):
        configs["spec_rule_config"] = load_boq_rule(SPEC_RULE_PACK_PATH)
    return configs


def _package(run_id: str) -> dict:
    if run_id not in _PACKAGE_CACHE:
        _PACKAGE_CACHE[run_id] = load_review_package(DATABASE_PATH, run_id)
    return _PACKAGE_CACHE[run_id]


def _get_package(run_id: str) -> dict:
    try:
        return _package(run_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _evidence_model(item: dict) -> Evidence:
    return Evidence(
        evidence_id=item["evidence_id"],
        evidence_hash=item["evidence_hash"],
        source_file_id=item["source_file_id"],
        page=item["page"],
        locator=item["locator"],
        raw_value=item["raw_value"],
        normalized_value=item["normalized_value"],
        unit=item["unit"],
        extraction_method=item["extraction_method"],
        extraction_quality=ExtractionQuality(item["extraction_quality"]),
        extraction_quality_reason=item["quality_reason"],
        bbox=tuple(item["bbox"]) if item.get("bbox") else None,
        crop_reference=item.get("crop_reference"),
        snippet_text=item.get("snippet_text"),
        table_id=item.get("table_id"),
        row_id=item.get("row_id"),
        row_bbox=tuple(item["row_bbox"]) if item.get("row_bbox") else None,
        worksheet_name=item.get("worksheet_name"),
        cell_ref=item.get("cell_ref"),
        formula_text=item.get("formula_text"),
    )


def _source_candidates() -> list[Path]:
    return [
        PROJECT_DIR / "sample_data" / "private",
        PROJECT_DIR / "sample_data",
        PROJECT_DIR / "synthetic_demo" / "input",
        PROJECT_DIR / "synthetic_demo",
        PROJECT_DIR / "data",
        PROJECT_DIR,
    ]


def _source_bytes(package: dict, source_file_id: str) -> bytes | None:
    """Resolve source bytes: in-session uploads first, then files on disk
    verified against the recorded SHA-256 — never an unchecked file."""
    if source_file_id in _UPLOADED_CONTENT:
        return _UPLOADED_CONTENT[source_file_id]
    source = next(
        (s for s in package["source_files"] if s["source_file_id"] == source_file_id),
        None,
    )
    if source is None:
        return None
    if source_file_id in _SOURCE_PATH_CACHE:
        path = _SOURCE_PATH_CACHE[source_file_id]
        return path.read_bytes() if path else None
    resolved: Path | None = None
    for directory in _source_candidates():
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if not path.is_file() or path.name != source["file_name"]:
                continue
            if sha256(path.read_bytes()).hexdigest() == source["file_hash"]:
                resolved = path
                break
        if resolved:
            break
    _SOURCE_PATH_CACHE[source_file_id] = resolved
    return resolved.read_bytes() if resolved else None


def _evidence_item(package: dict, evidence_id: str) -> dict:
    item = next(
        (e for e in package["evidence"] if e["evidence_id"] == evidence_id), None
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Evidence not in this run")
    return item


# ---------------------------------------------------------------- meta


@app.get("/api/meta")
def meta() -> JSONResponse:
    cfg = _configs()
    scope_manifest = cfg["scope_manifest"]
    sources_by_id = {
        item["source_id"]: item for item in cfg["source_manifest"]["sources"]
    }
    roles = []
    for role, source_id in scope_manifest["source_ids_by_role"].items():
        expected = sources_by_id[source_id]
        roles.append(
            {
                "role": role,
                "file_name": expected["file_name"],
                "sha256": expected["sha256"],
                "page_count": expected["page_count"],
            }
        )
    boq = None
    if scope_manifest.get("boq_check"):
        expected_boq = next(
            (
                item
                for item in cfg["source_manifest"].get("inventory", [])
                if item.get("source_id")
                == scope_manifest["boq_check"].get("source_inventory_id")
            ),
            None,
        )
        if expected_boq:
            boq = {
                "file_name": expected_boq["file_name"],
                "sha256": expected_boq["sha256"],
                "sheet_name": scope_manifest["boq_check"].get("sheet_name"),
            }
    return _json(
        {
            "project_reference": scope_manifest.get("project_reference"),
            "synthetic": str(scope_manifest.get("project_reference") or "").startswith(
                "SYNTHETIC-"
            ),
            "project_dir": str(PROJECT_DIR),
            "rule_pack_version": scope_manifest.get("rule_pack_version"),
            "severity_policy_version": cfg["rule_config"].get(
                "severity_policy_version"
            ),
            "roles": roles,
            "boq": boq,
            "llm": llm_status(),
            "tables": [
                {
                    "table_id": t["table_id"],
                    "display_name": t.get("display_name"),
                    "role": t.get("role"),
                    "pages": [p["page"] for p in t.get("pages", [])],
                    "structure_type": t.get("structure_type"),
                }
                for t in scope_manifest.get("tables", [])
            ],
            "identity_fields": cfg["rule_config"].get("identity_fields", []),
            "tested_field": cfg["rule_config"].get("tested_field"),
        }
    )


@app.get("/api/llm-status")
def llm() -> JSONResponse:
    return _json(llm_status())


# ---------------------------------------------------------------- runs


@app.get("/api/runs")
def runs() -> JSONResponse:
    return _json({"runs": list_recent_runs(DATABASE_PATH)})


@app.get("/api/runs/{run_id}/package")
def package(run_id: str) -> JSONResponse:
    return _json(_get_package(run_id))


@app.get("/api/runs/{run_id}/stats")
def stats(run_id: str) -> JSONResponse:
    pkg = _get_package(run_id)
    return _json(run_stats(pkg, _configs()["scope_manifest"]))


@app.get("/api/runs/{run_id}/reconciliation")
def reconciliation(run_id: str) -> JSONResponse:
    pkg = _get_package(run_id)
    scope = _configs()["scope_manifest"]
    recon = build_reconciliation(pkg, scope)
    result_by_id = {r["result_id"]: r for r in pkg["check_results"]}
    absence_rows = []
    for finding in pkg.get("findings", []):
        if not finding["rule_id"].startswith("R-PR"):
            continue
        proof = absence_proof(
            finding,
            result_by_id.get(finding["result_id"], {}),
            pkg,
            scope,
        )
        if proof:
            absence_rows.append(proof)
    recon["absence_proofs"] = absence_rows
    return _json(recon)


@app.get("/api/runs/{run_id}/deviation")
def deviation(run_id: str, narrate: bool = True) -> JSONResponse:
    pkg = _get_package(run_id)
    analysis = analyze_deviation(pkg, _configs()["scope_manifest"])
    payload: dict[str, Any] = {"analysis": analysis}
    key = (run_id, "brief")
    if narrate:
        if key not in _NARRATION_CACHE:
            try:
                _NARRATION_CACHE[key] = narrator.narrate_deviation_brief(analysis)
            except Exception as exc:  # narration must never break the view
                _NARRATION_CACHE[key] = {
                    "text": "",
                    "raw": None,
                    "blocked_claims": [],
                    "badge": f"Narration unavailable: {exc}",
                    "used_llm": False,
                }
        payload["brief"] = _NARRATION_CACHE[key]
    return _json(payload)


@app.get("/api/runs/{run_id}/deviation/fix-preview/{group_key}/narrate")
def fix_preview_narration(run_id: str, group_key: str) -> JSONResponse:
    key = (run_id, f"fix:{group_key}")
    if key not in _NARRATION_CACHE:
        pkg = _get_package(run_id)
        analysis = analyze_deviation(pkg, _configs()["scope_manifest"])
        group = next(
            (g for g in analysis["groups"] if g["key"] == group_key), None
        )
        if group is None:
            raise HTTPException(status_code=404, detail="Group not found")
        try:
            _NARRATION_CACHE[key] = narrator.narrate_fix_preview(group)
        except Exception as exc:
            _NARRATION_CACHE[key] = {
                "text": "",
                "raw": None,
                "blocked_claims": [],
                "badge": f"Narration unavailable: {exc}",
                "used_llm": False,
            }
    return _json(_NARRATION_CACHE[key])


@app.get("/api/runs/{run_id}/findings/{finding_id}/observation")
def observation(run_id: str, finding_id: str) -> JSONResponse:
    pkg = _get_package(run_id)
    finding = next(
        (f for f in pkg["findings"] if f["finding_id"] == finding_id), None
    )
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not in this run")
    result = next(
        (
            r
            for r in pkg["check_results"]
            if r["result_id"] == finding["result_id"]
        ),
        {},
    )
    evidence_by_id = {e["evidence_id"]: e for e in pkg["evidence"]}
    source_by_id = {s["source_file_id"]: s for s in pkg["source_files"]}
    linked = [
        evidence_by_id[eid]
        for eid in result.get("evidence_ids", [])
        if eid in evidence_by_id
    ]
    return _json(
        draft_observation(finding, result, linked, source_by_id)
    )


@app.post("/api/runs/{run_id}/findings/{finding_id}/decision")
def decision(
    run_id: str, finding_id: str, payload: dict = Body(...)
) -> JSONResponse:
    try:
        event_id = record_review_decision(
            DATABASE_PATH,
            finding_id,
            ReviewStatus(str(payload.get("decision", ""))),
            str(payload.get("reason", "")),
            actor_label=str(payload.get("actor") or "Prototype demo reviewer"),
        )
    except FileLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _invalidate(run_id)
    return _json({"event_id": event_id})


@app.get("/api/runs/{run_id}/evidence/search")
def evidence_search(run_id: str, q: str = Query(...)) -> JSONResponse:
    rows = search_evidence(DATABASE_PATH, q, run_id=run_id)
    return _json({"rows": rows})


@app.get("/api/runs/{run_id}/evidence/{evidence_id}/crop")
def evidence_crop(run_id: str, evidence_id: str) -> Response:
    pkg = _get_package(run_id)
    item = _evidence_item(pkg, evidence_id)
    content = _source_bytes(pkg, item["source_file_id"])
    if content is None:
        raise HTTPException(
            status_code=404,
            detail="Source bytes not available on disk for this run",
        )
    try:
        png = render_evidence_crop(content, _evidence_model(item))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png")


@app.get("/api/runs/{run_id}/evidence/{evidence_id}/page")
def evidence_page(run_id: str, evidence_id: str) -> Response:
    pkg = _get_package(run_id)
    item = _evidence_item(pkg, evidence_id)
    content = _source_bytes(pkg, item["source_file_id"])
    if content is None:
        raise HTTPException(
            status_code=404,
            detail="Source bytes not available on disk for this run",
        )
    try:
        png = render_page(content, int(item["page"]))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png")


@app.get("/api/runs/{run_id}/copilot")
def copilot(run_id: str, q: str = Query(...)) -> JSONResponse:
    pkg = _get_package(run_id)
    evidence_by_id = {e["evidence_id"]: e for e in pkg["evidence"]}
    result_by_id = {r["result_id"]: r for r in pkg["check_results"]}
    source_by_id = {s["source_file_id"]: s for s in pkg["source_files"]}
    response = answer_question(
        q,
        pkg["check_results"],
        pkg["findings"],
        evidence_by_id,
        result_by_id,
        source_by_id,
    )
    payload: dict[str, Any] = {
        "answer": response["answer"],
        "entries": response["entries"],
    }
    chunks = [
        {
            "kind": entry["kind"],
            "label": entry["label"],
            "text": entry["text"],
            "finding_id": entry.get("finding_id"),
            "table_id": entry.get("table_id"),
            "citations": entry["citations"],
        }
        for entry in response["entries"]
    ]
    if chunks and llm_status().get("mode") == "llm":
        cache_key = (run_id, f"copilot:{q}")
        if cache_key not in _NARRATION_CACHE:
            try:
                _NARRATION_CACHE[cache_key] = narrator.answer_question(
                    q, chunks, response["answer"]
                )
            except Exception as exc:
                _NARRATION_CACHE[cache_key] = {
                    "text": "",
                    "badge": f"Narration unavailable: {exc}",
                    "blocked_claims": [],
                    "citations": [],
                }
        payload["narration"] = _NARRATION_CACHE[cache_key]
    return _json(payload)


@app.get("/api/runs/{run_id}/export.json")
def export_json(run_id: str) -> JSONResponse:
    pkg = _get_package(run_id)
    return JSONResponse(
        pkg,
        headers={
            "Content-Disposition": f'attachment; filename="dpr-trace-{run_id}.json"'
        },
    )


@app.get("/api/runs/{run_id}/export.pdf")
def export_pdf(run_id: str) -> Response:
    pkg = _get_package(run_id)
    try:
        pdf = render_review_pdf(pkg)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="dpr-trace-{run_id}.pdf"'
        },
    )


@app.get("/api/runs/{run_id}/proof.zip")
def proof_zip(run_id: str) -> Response:
    pkg = _get_package(run_id)
    stats = run_stats(pkg, _configs()["scope_manifest"])
    view = _assurance(run_id)
    data = build_proof_pack(pkg, stats, assurance=view, ledger=list_governance_events(DATABASE_PATH, run_id))
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="dpr-trace-proof-{run_id}.zip"'
        },
    )


@app.get("/api/portfolio")
def portfolio() -> JSONResponse:
    summary_files = sorted(
        (PROJECT_DIR / "runs").glob("*/portfolio_summary.json")
    ) + sorted((PROJECT_DIR / "runs").glob("portfolio_summary.json"))
    rows = []
    for path in summary_files:
        try:
            summaries = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(summaries, dict):
            summaries = summaries.get("projects", [summaries])
        for item in summaries:
            if item.get("error"):
                rows.append({"project": item.get("project", "?"), "error": True})
                continue
            counts = item.get("counts") or {}
            project_name = item.get("project", "?")
            marker = PROJECT_DIR / project_name / "SYNTHETIC-ONLY.txt"
            synthetic = marker.exists() or "synthetic" in project_name.lower()
            rows.append(
                {
                    "project": project_name,
                    "mode": "SYNTHETIC" if synthetic else "sample",
                    "run_id": str(item.get("run_id", ""))[:12],
                    "checks": sum(counts.values()) if counts else None,
                    "pass": counts.get("PASS"),
                    "finding": counts.get("FINDING"),
                    "not_assessed": counts.get("NOT_ASSESSED"),
                }
            )
    return _json({"rows": rows})


# ---------------------------------------------------------------- actions


@app.post("/api/validate")
async def validate(
    sources: list[UploadFile] = File(...),
    workbook: UploadFile | None = File(None),
    project_reference: str = Form(""),
) -> JSONResponse:
    """Manifest-scoped validation run — same rules as the workbench."""
    cfg = _configs()
    source_manifest = cfg["source_manifest"]
    scope_manifest = cfg["scope_manifest"]
    expected_by_hash = {
        item["sha256"]: item for item in source_manifest.get("sources", [])
    }
    required_roles = list(scope_manifest["source_ids_by_role"])
    source_inputs: dict[str, tuple[Any, bytes]] = {}
    rejected: list[str] = []
    audit: list[dict] = []
    for upload in sources:
        content = await upload.read()
        try:
            source = inspect_pdf(upload.filename or "upload.pdf", content)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Could not read {upload.filename}: {exc}",
            ) from exc
        expected = expected_by_hash.get(source.file_hash)
        role = str(expected["role"]) if expected else None
        status = "Verified"
        if expected is None:
            status = "Rejected · outside configured source set"
            rejected.append(upload.filename or "?")
        elif role not in required_roles or role in source_inputs:
            status = "Rejected · duplicate or unused role"
            rejected.append(upload.filename or "?")
        else:
            source_inputs[role] = (source, content)
            _UPLOADED_CONTENT[source.source_file_id] = content
        audit.append(
            {
                "file": upload.filename,
                "sha256_prefix": source.file_hash[:12],
                "role": role or "—",
                "status": status,
            }
        )
    boq_input = None
    if workbook is not None and (workbook.filename or ""):
        boq_scope = scope_manifest.get("boq_check", {})
        expected_boq = next(
            (
                item
                for item in source_manifest.get("inventory", [])
                if item.get("source_id") == boq_scope.get("source_inventory_id")
            ),
            None,
        )
        if expected_boq is None:
            raise HTTPException(
                status_code=422,
                detail="The uploaded workbook is not configured in the source inventory.",
            )
        boq_content = await workbook.read()
        boq_source = source_file_from_bytes(
            workbook.filename or "workbook.xlsx", boq_content, page_count=0
        )
        if boq_source.file_hash != expected_boq.get("sha256"):
            raise HTTPException(
                status_code=422,
                detail=(
                    "BOQ run blocked: workbook SHA-256 does not match the "
                    "inventoried source version."
                ),
            )
        if boq_source.file_name != expected_boq.get("file_name"):
            raise HTTPException(
                status_code=422,
                detail="BOQ run blocked: workbook name does not match the inventory record.",
            )
        boq_input = (boq_source, boq_content)
        _UPLOADED_CONTENT[boq_source.source_file_id] = boq_content
        audit.append(
            {
                "file": workbook.filename,
                "sha256_prefix": boq_source.file_hash[:12],
                "role": "optional BOQ worksheet",
                "status": "Verified",
            }
        )
    missing = [role for role in required_roles if role not in source_inputs]
    if missing:
        return _json(
            {
                "run_id": None,
                "missing_roles": missing,
                "rejected": rejected,
                "audit": audit,
            }
        )
    try:
        bundle = run_configured_validation(
            source_inputs=source_inputs,
            source_manifest=source_manifest,
            scope_manifest=scope_manifest,
            rule_config=cfg["rule_config"],
            project_reference=project_reference.strip()
            or scope_manifest.get("project_reference")
            or None,
            boq_input=boq_input,
            boq_rule_config=cfg["boq_rule_config"],
            boq_integrity_rule_config=(
                load_boq_rule(BOQ_INTEGRITY_RULE_PACK_PATH)
                if boq_input and BOQ_INTEGRITY_RULE_PACK_PATH.exists()
                else None
            ),
            span_rule_config=cfg["span_rule_config"],
            coverage_rule_config=cfg["coverage_rule_config"],
            presence_rule_config=cfg["presence_rule_config"],
            count_rule_config=cfg["count_rule_config"],
            spec_rule_config=cfg["spec_rule_config"],
        )
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"Run could not be completed: {exc}"
        ) from exc
    save_validation_bundle(DATABASE_PATH, bundle)
    counts: dict[str, int] = {}
    for result in bundle.results:
        counts[result.outcome.value] = counts.get(result.outcome.value, 0) + 1
    _PACKAGE_CACHE[bundle.run.run_id] = load_review_package(
        DATABASE_PATH, bundle.run.run_id
    )
    return _json(
        {
            "run_id": bundle.run.run_id,
            "counts": counts,
            "findings": len(bundle.findings),
            "evidence": len(bundle.evidence),
            "audit": audit,
            "rejected": rejected,
        }
    )


@app.post("/api/drawing-scan")
async def drawing_scan(
    file: UploadFile = File(...),
    page: int = Form(1),
    dpi: int = Form(150),
) -> JSONResponse:
    content = await file.read()
    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"Could not open PDF: {exc}"
        ) from exc
    try:
        scan = scan_drawing_page(document, max(1, int(page)), dpi=int(dpi))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _json(
        {
            "stats": scan.stats,
            "page_count": document.page_count,
            "image": base64.b64encode(scan.image_png).decode("ascii"),
        }
    )


# ------------------------------------------------------------- assurance


@lru_cache(maxsize=1)
def _engagement() -> dict[str, Any]:
    return load_engagement_config(ENGAGEMENT_CONFIG_PATH)


def _invalidate(run_id: str, *, package: bool = True) -> None:
    """Drop cached views. Governance events never change the sealed package,
    so sign-offs, notes, responses and vouching keep the package cached."""
    if package:
        _PACKAGE_CACHE.pop(run_id, None)
    _ASSURANCE_CACHE.pop(run_id, None)


def _assurance(run_id: str) -> dict[str, Any]:
    if run_id not in _ASSURANCE_CACHE:
        pkg = _get_package(run_id)
        _ASSURANCE_CACHE[run_id] = build_assurance(
            pkg, _configs()["scope_manifest"], _engagement(),
            list_governance_events(DATABASE_PATH, run_id),
        )
    return _ASSURANCE_CACHE[run_id]


def _actor(payload: dict) -> str:
    actor = " ".join(str(payload.get("actor") or "").split())
    if not actor:
        raise HTTPException(status_code=422, detail="Set your name (top right) before recording governance actions.")
    return actor[:80]


def _governed(run_id: str, action) -> JSONResponse:
    seal_root = _assurance(run_id)["seal"]["root"]
    try:
        result = action(seal_root)
    except FileLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _invalidate(run_id, package=False)
    return _json({"event": result, "state": _assurance(run_id)["state"]})


@app.get("/api/engagement")
def engagement_config() -> JSONResponse:
    return _json(_engagement())


@app.get("/api/runs/{run_id}/assurance")
def assurance_overview(run_id: str) -> JSONResponse:
    view = _assurance(run_id)
    return _json({key: value for key, value in view.items() if key not in ("deviation",)})


@app.get("/api/runs/{run_id}/assurance/sampling")
def assurance_sampling(
    run_id: str,
    confidence: str | None = None,
    tolerable_inr: str | None = None,
    expected_pct: str | None = None,
    seed: str | None = None,
) -> JSONResponse:
    view = _assurance(run_id)
    overrides = {k: v for k, v in {"confidence": confidence, "tolerable_inr": tolerable_inr,
                                   "expected_pct": expected_pct, "seed": seed}.items() if v not in (None, "")}
    if not overrides:
        return _json(view["sampling"])
    try:
        return _json(build_sampling(_get_package(run_id), _engagement(), view["materiality"],
                                    view["state"]["vouching"], overrides))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/runs/{run_id}/assurance/what-if")
def assurance_what_if(run_id: str, overall_pct: str = Query(...), performance_pct: str | None = None) -> JSONResponse:
    """Materiality sensitivity: recompute OM/PM/CT for a different percentage."""
    config = json.loads(json.dumps(_engagement()))
    config["materiality"]["overall_pct"] = overall_pct
    if performance_pct:
        config["materiality"]["performance_pct"] = performance_pct
    try:
        materiality = compute_materiality(_get_package(run_id), config)
    except (ArithmeticError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _json(materiality)


@app.get("/api/runs/{run_id}/assurance/forensics")
def assurance_forensics(run_id: str) -> JSONResponse:
    return _json(_assurance(run_id)["forensics"])


@app.get("/api/runs/{run_id}/ledger")
def ledger(run_id: str) -> JSONResponse:
    _get_package(run_id)
    events = list_governance_events(DATABASE_PATH, run_id)
    return _json({"events": events, "verification": _assurance(run_id)["chain"]})


@app.get("/api/runs/{run_id}/ledger/verify")
def ledger_verify(run_id: str) -> JSONResponse:
    """Re-derive the seal from the stored records and replay the whole chain."""
    _invalidate(run_id)
    pkg = _get_package(run_id)
    seal = content_seal(pkg)
    events = list_governance_events(DATABASE_PATH, run_id)
    return _json({"seal": seal, "chain": verify_governance_chain(events, run_id, seal["root"])})


@app.get("/api/runs/{run_id}/seal")
def seal(run_id: str) -> JSONResponse:
    return _json(_assurance(run_id)["seal"])


@app.get("/api/runs/{run_id}/seal/proof/{record_id}")
def seal_proof(run_id: str, record_id: str) -> JSONResponse:
    try:
        return _json(inclusion_proof(_get_package(run_id), record_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Record not in this run: {record_id}") from exc


@app.post("/api/runs/{run_id}/assurance/signoff")
def assurance_signoff(run_id: str, payload: dict = Body(...)) -> JSONResponse:
    actor = _actor(payload)
    return _governed(run_id, lambda root: workflow.sign_off(
        DATABASE_PATH, run_id, root, _engagement(), section=str(payload.get("section") or ""),
        role=str(payload.get("role") or ""), actor=actor, comment=payload.get("comment")))


@app.post("/api/runs/{run_id}/assurance/notes")
def assurance_note(run_id: str, payload: dict = Body(...)) -> JSONResponse:
    actor = _actor(payload)
    return _governed(run_id, lambda root: workflow.raise_note(
        DATABASE_PATH, run_id, root, _engagement(), target=str(payload.get("target") or ""),
        text=str(payload.get("text") or ""), actor=actor))


@app.post("/api/runs/{run_id}/assurance/notes/{note_id}/respond")
def assurance_note_respond(run_id: str, note_id: str, payload: dict = Body(...)) -> JSONResponse:
    actor = _actor(payload)
    return _governed(run_id, lambda root: workflow.respond_note(
        DATABASE_PATH, run_id, root, _engagement(), note_id=note_id, text=str(payload.get("text") or ""),
        actor=actor))


@app.post("/api/runs/{run_id}/assurance/notes/{note_id}/clear")
def assurance_note_clear(run_id: str, note_id: str, payload: dict = Body(...)) -> JSONResponse:
    actor = _actor(payload)
    return _governed(run_id, lambda root: workflow.clear_note(
        DATABASE_PATH, run_id, root, _engagement(), note_id=note_id, actor=actor))


@app.post("/api/runs/{run_id}/assurance/mgmt-response")
def assurance_mgmt_response(run_id: str, payload: dict = Body(...)) -> JSONResponse:
    actor = _actor(payload)
    return _governed(run_id, lambda root: workflow.record_management_response(
        DATABASE_PATH, run_id, root, finding_id=str(payload.get("finding_id") or ""),
        response=str(payload.get("response") or ""), owner=str(payload.get("owner") or ""),
        target_date=payload.get("target_date") or None, actor=actor))


@app.post("/api/runs/{run_id}/assurance/vouch")
def assurance_vouch(run_id: str, payload: dict = Body(...)) -> JSONResponse:
    actor = _actor(payload)
    return _governed(run_id, lambda root: workflow.record_vouching(
        DATABASE_PATH, run_id, root, result_id=str(payload.get("result_id") or ""),
        vouched_inr=payload.get("vouched_inr"), note=payload.get("note"), actor=actor))


@app.get("/api/compare")
def compare(base: str = Query(...), target: str = Query(...)) -> JSONResponse:
    if base == target:
        raise HTTPException(status_code=422, detail="Pick two different runs to compare.")
    return _json(compare_runs(_get_package(base), _get_package(target)))


@app.get("/api/runs/{run_id}/export/workpaper.xlsx")
def export_workpaper(run_id: str) -> Response:
    data = build_workpaper(_assurance(run_id), _get_package(run_id), list_governance_events(DATABASE_PATH, run_id))
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="dpr-trace-workpaper-{run_id}.xlsx"'},
    )


@app.get("/api/runs/{run_id}/export/report.pdf")
def export_factual_report(run_id: str) -> Response:
    data = render_factual_findings_pdf(_assurance(run_id), _get_package(run_id))
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="dpr-trace-factual-findings-{run_id}.pdf"'},
    )


# ------------------------------------------------------------- static UI

app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
