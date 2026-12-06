"""Local Streamlit workbench for manifest-scoped DPR validation."""

# ruff: noqa: E402 — .env must load before project paths and LLM keys resolve.

from __future__ import annotations

from dpr_trace.env import load_env, llm_status

load_env()  # .env can supply DPR_TRACE_PROJECT + LLM keys — first, always

import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from dpr_trace.configuration import (
    load_boq_rule,
    load_validation_configuration,
    load_yaml,
    validate_boq_rule,
)
from dpr_trace.adapters.pdf_tables import discover_candidate_pages
from dpr_trace.export import render_review_pdf
from dpr_trace.extractors.pdf import inspect_pdf, render_evidence_crop
from dpr_trace.models import Evidence, ReviewStatus, SourceFile
from dpr_trace.observations import draft_observation
from dpr_trace.copilot import answer_question
from dpr_trace.deviation import analyze_deviation
from dpr_trace.llm import narrator
from dpr_trace.llm.agent import DeviationAgent
from dpr_trace.provenance import source_file_from_bytes
from dpr_trace.reconciliation import absence_proof, build_reconciliation
from dpr_trace.stats import run_stats
from dpr_trace import viz
from dpr_trace.storage import (
    list_recent_runs,
    load_review_package,
    record_review_decision,
    save_validation_bundle,
    search_evidence,
)
from dpr_trace.validation import run_configured_validation


PROJECT_DIR = Path(os.environ.get("DPR_TRACE_PROJECT", ".")).resolve()
DATABASE_PATH = PROJECT_DIR / ".dpr_trace" / "dpr_trace.sqlite"
SOURCE_MANIFEST_PATH = PROJECT_DIR / "data/manifest.json"
SCOPE_MANIFEST_PATH = PROJECT_DIR / "config/scope_manifest.yaml"
RULE_PACK_PATH = PROJECT_DIR / "config/rules/r-ch-01.yaml"
BOQ_RULE_PACK_PATH = PROJECT_DIR / "config/rules/r-boq-01.yaml"
SPAN_RULE_PACK_PATH = PROJECT_DIR / "config/rules/r-st-01.yaml"
COVERAGE_RULE_PACK_PATH = PROJECT_DIR / "config/rules/r-cov-01.yaml"
PRESENCE_RULE_PACK_PATH = PROJECT_DIR / "config/rules/r-pr-01.yaml"
COUNT_RULE_PACK_PATH = PROJECT_DIR / "config/rules/r-cnt-01.yaml"
BOQ_INTEGRITY_RULE_PACK_PATH = PROJECT_DIR / "config/rules/r-boq-02.yaml"


def main() -> None:
    st.set_page_config(page_title="DPR Trace", layout="wide")
    _apply_workbench_theme()
    st.markdown(
        """
        <div class="dpr-head">
          <div class="dpr-mark">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
              <path d="M3 16 L21 16" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round"/>
              <path d="M6 16 L6 12" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round"/>
              <path d="M12 16 L12 9.5" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round"/>
              <path d="M18 16 L18 12" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round"/>
              <circle cx="12" cy="6.5" r="1.7" fill="#ffffff"/>
            </svg>
          </div>
          <div>
            <div class="dpr-title">DPR Trace</div>
            <div class="dpr-sub">Evidence-linked validation for highway DPR appraisal — every result reproducible from its cited source</div>
          </div>
        </div>
        <div class="dpr-flow">
          <div class="dpr-step"><b><span class="n">1</span>Ingest</b>Manifest-listed sources verified by SHA-256 before anything runs</div>
          <div class="dpr-step"><b><span class="n">2</span>Extract</b>Anchored table rows cited to page, cell and bounding box</div>
          <div class="dpr-step"><b><span class="n">3</span>Check</b>Six deterministic rule families — chainage, span, presence, declared counts, coverage, BOQ integrity</div>
          <div class="dpr-step"><b><span class="n">4</span>Review</b>Findings drafted with their citations; the officer decides</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    try:
        source_manifest, scope_manifest, rule_config = load_validation_configuration(
            SOURCE_MANIFEST_PATH, SCOPE_MANIFEST_PATH, RULE_PACK_PATH
        )
        boq_rule_config = None
        if scope_manifest.get("boq_check"):
            boq_rule_config = load_boq_rule(BOQ_RULE_PACK_PATH)
            validate_boq_rule(boq_rule_config, scope_manifest)
        span_rule_config = None
        if any(item.get("span_check") for item in scope_manifest.get("comparisons", [])):
            span_rule_config = load_boq_rule(SPAN_RULE_PACK_PATH)
        coverage_rule_config = None
        if scope_manifest.get("coverage_check"):
            coverage_rule_config = load_boq_rule(COVERAGE_RULE_PACK_PATH)
        presence_rule_config = None
        if any(
            item.get("check_type") == "presence"
            for item in scope_manifest.get("comparisons", [])
        ):
            presence_rule_config = load_boq_rule(PRESENCE_RULE_PACK_PATH)
        count_rule_config = None
        if scope_manifest.get("declared_count_checks"):
            count_rule_config = load_boq_rule(COUNT_RULE_PACK_PATH)
    except Exception as exc:
        st.error(f"Validation configuration could not be loaded: {exc}")
        return

    project_reference = str(scope_manifest.get("project_reference") or "")
    if project_reference.startswith("SYNTHETIC-"):
        st.warning(
            f"Synthetic demo project (SYNTHETIC MODE — {PROJECT_DIR}): upload the generated "
            "files from synthetic_demo/input. Other files do not match this demo manifest and are "
            "rejected; these results do not represent an NHAI project."
        )
    else:
        st.info(
            f"Project: {project_reference or 'configured sample'} · "
            f"project dir {PROJECT_DIR} "
            "(set DPR_TRACE_PROJECT to run a different project)"
        )

    recent_runs = list_recent_runs(DATABASE_PATH)
    if recent_runs:
        st.sidebar.subheader("Saved runs")
        selected_run_id = st.sidebar.selectbox(
            "Recent local runs",
            [run["run_id"] for run in recent_runs],
            format_func=lambda run_id: _run_label(run_id, recent_runs),
        )
        st.session_state["active_run_id"] = selected_run_id
    st.sidebar.caption(
        "Prototype for NHAI Innovation Hackathon 8.0 — deterministic checks, "
        "citation-gated results, officer-owned decisions."
    )
    _render_llm_sidebar()

    with st.container(border=True):
        st.subheader("1 · Add source documents")
        st.caption(
            "Upload the hash-listed PDFs required by this run. The workbook is optional and checked only on its configured sheet."
        )
        pdf_column, workbook_column = st.columns([2, 1])
        with pdf_column:
            uploads = st.file_uploader(
                "Required source PDFs",
                type=["pdf"],
                accept_multiple_files=True,
            )
        with workbook_column:
            boq_upload = st.file_uploader(
                "Optional BOQ workbook",
                type=["xlsx"],
                accept_multiple_files=False,
                key="boq_upload",
            )
    required_roles = list(scope_manifest["source_ids_by_role"])
    expected_by_hash = {
        item["sha256"]: item for item in source_manifest.get("sources", [])
    }
    source_inputs: dict[str, tuple[SourceFile, bytes]] = {}
    content_by_source: dict[str, bytes] = {}
    rejected_files: list[str] = []
    upload_audit: list[dict] = []
    for upload in uploads:
        content = upload.getvalue()
        try:
            source = inspect_pdf(upload.name, content)
        except Exception as exc:
            st.error(f"Could not read {upload.name}: {exc}")
            return
        expected = expected_by_hash.get(source.file_hash)
        if expected is None:
            rejected_files.append(upload.name)
            upload_audit.append({
                "Uploaded file": upload.name,
                "SHA-256 prefix": source.file_hash[:12],
                "Manifest role": "No exact hash match",
                "Status": "Rejected · outside configured source set",
            })
            continue
        role = str(expected["role"])
        if role not in required_roles or role in source_inputs:
            rejected_files.append(upload.name)
            upload_audit.append({
                "Uploaded file": upload.name,
                "SHA-256 prefix": source.file_hash[:12],
                "Manifest role": role,
                "Status": "Rejected · duplicate or unused role",
            })
            continue
        source_inputs[role] = (source, content)
        content_by_source[source.source_file_id] = content
        upload_audit.append({
            "Uploaded file": upload.name,
            "SHA-256 prefix": source.file_hash[:12],
            "Manifest role": role,
            "Status": "Verified",
        })

    boq_input: tuple[SourceFile, bytes] | None = None
    if boq_upload is not None:
        inventory = source_manifest.get("inventory", [])
        boq_scope = scope_manifest.get("boq_check", {})
        expected_boq = next((
            item for item in inventory
            if item.get("source_id") == boq_scope.get("source_inventory_id")
        ), None)
        if expected_boq is None:
            st.error("The uploaded workbook is not configured in the source inventory.")
            return
        boq_content = boq_upload.getvalue()
        boq_source = source_file_from_bytes(boq_upload.name, boq_content, page_count=0)
        if boq_source.file_hash != expected_boq.get("sha256"):
            st.error(
                "BOQ run blocked: workbook SHA-256 does not match the inventoried source version. "
                "Remove it to run the PDF checks only, or create a new source manifest version."
            )
            return
        if boq_source.file_name != expected_boq.get("file_name"):
            st.error("BOQ run blocked: workbook name does not match the inventory record.")
            return
        boq_input = (boq_source, boq_content)
        content_by_source[boq_source.source_file_id] = boq_content

    manifest_rows = []
    sources_by_id = {item["source_id"]: item for item in source_manifest["sources"]}
    for role, source_id in scope_manifest["source_ids_by_role"].items():
        expected = sources_by_id[source_id]
        actual = source_inputs.get(role, (None, None))[0]
        uploaded_same_name = any(
            row["Uploaded file"] == expected["file_name"]
            and row["Status"] != "Verified"
            for row in upload_audit
        )
        manifest_rows.append({
            "Role": role,
            "Configured file": expected["file_name"],
            "Expected hash": expected["sha256"][:12] + "…",
            "Uploaded file": actual.file_name if actual else (
                expected["file_name"] + " · hash mismatch" if uploaded_same_name
                else "No exact manifest match"
            ),
            "Live hash": actual.file_hash[:12] + "…" if actual else "—",
            "Status": "Verified" if actual else (
                "Hash mismatch" if uploaded_same_name else "Missing / rejected"
            ),
            "Pages": actual.page_count if actual else expected["page_count"],
        })
    if scope_manifest.get("boq_check"):
        expected_boq = next((
            item for item in source_manifest.get("inventory", [])
            if item.get("source_id") == scope_manifest["boq_check"].get("source_inventory_id")
        ), None)
        if expected_boq:
            live_boq_hash = (
                boq_input[0].file_hash[:12] + "…" if boq_input else "—"
            )
            manifest_rows.append({
                "Role": "optional BOQ worksheet",
                "Configured file": expected_boq["file_name"],
                "Expected hash": expected_boq["sha256"][:12] + "…",
                "Uploaded file": boq_upload.name if boq_upload else "Not uploaded · optional",
                "Live hash": live_boq_hash,
                "Status": "Verified" if boq_input else "Not checked · optional",
                "Pages": 0,
            })
    st.subheader("2 · Verify sources and run checks")
    st.caption(
        "Each required role must be matched by the exact manifest bytes. "
        "Rehashing happens live on upload — a changed file is a new source version, not a silent edit."
    )
    st.dataframe(manifest_rows, width="stretch", hide_index=True)
    with st.expander("Full SHA-256 provenance", expanded=False):
        full_hash_rows = []
        for role, source_id in scope_manifest["source_ids_by_role"].items():
            expected = sources_by_id[source_id]
            actual = source_inputs.get(role, (None, None))[0]
            full_hash_rows.append({
                "Role": role,
                "Expected SHA-256": expected["sha256"],
                "Observed SHA-256": actual.file_hash if actual else None,
            })
        st.dataframe(full_hash_rows, width="stretch", hide_index=True)
    if upload_audit:
        with st.expander(f"Uploaded-file audit · {len(upload_audit)} files", expanded=bool(rejected_files)):
            st.dataframe(upload_audit, width="stretch", hide_index=True)
    if rejected_files:
        st.warning(
            "These files were rejected from this run because their hashes do not match the active manifest: "
            + ", ".join(rejected_files)
        )

    if not uploads and boq_upload is None:
        with st.container(border=True):
            st.subheader("Ready to validate")
            st.write(
                f"Add the {len(required_roles)} configured PDF source files above to enable a run. "
                "Every upload is matched by SHA-256 — files outside the manifest are rejected, "
                "not guessed at."
            )
            st.caption(
                f"Chainage rule: tested field {rule_config['tested_field']} (excluded from identity) · "
                f"identity fields {', '.join(rule_config['identity_fields'])}."
            )
        run_id = st.session_state.get("active_run_id")
        if run_id:
            try:
                saved_package = load_review_package(DATABASE_PATH, run_id)
                allowed_hashes = {
                    item["sha256"]
                    for item in source_manifest.get("sources", [])
                    + source_manifest.get("inventory", [])
                }
                saved_hashes = {
                    item["file_hash"] for item in saved_package["source_files"]
                }
                expected_hashes = {
                    sources_by_id[source_id]["sha256"]
                    for source_id in scope_manifest["source_ids_by_role"].values()
                }
                same_scope = (
                    expected_hashes.issubset(saved_hashes)
                    and saved_hashes.issubset(allowed_hashes)
                    and saved_package["run"]["rule_pack_version"]
                    == scope_manifest.get("rule_pack_version")
                )
                if same_scope:
                    _render_run(saved_package, {}, source_manifest)
                else:
                    st.info(
                        "The selected saved run uses a different source version or rule pack. "
                        "It is hidden from this scope to avoid a misleading comparison."
                    )
            except Exception as exc:
                st.error(f"Could not load the saved run: {exc}")
        return

    missing_roles = [role for role in required_roles if role not in source_inputs]
    if missing_roles:
        st.error(
            "Run blocked. No checks were run. Add the exact manifest-listed source file(s) for role(s): "
            + ", ".join(missing_roles)
        )
        return

    project_reference = st.text_input(
        "Project reference (optional)",
        value=str(scope_manifest.get("project_reference") or ""),
    )
    with st.expander("Run scope and matching rule", expanded=False):
        for table in scope_manifest["tables"]:
            pages = ", ".join(str(item["page"]) for item in table["pages"])
            st.write(f"{table['display_name']} · role {table['role']} · PDF page(s) {pages}")
        st.write(
            f"Identity fields: {', '.join(rule_config['identity_fields'])}; "
            f"tested field excluded: {rule_config['tested_field']}; "
            f"supporting fields: {', '.join(rule_config.get('supporting_fields', [])) or 'none'}."
        )

    with st.expander("Table-like page discovery — suggestions only", expanded=False):
        st.caption(
            "This scan suggests text-layer pages with chainage/structure signals. "
            "It does not add pages to the configured validation scope."
        )
        if st.button("Scan uploaded sources for candidate pages"):
            discovery_rows = []
            for role, (source, content) in source_inputs.items():
                for candidate in discover_candidate_pages(content):
                    discovery_rows.append({"Source role": role, **candidate})
            st.dataframe(discovery_rows, width="stretch", hide_index=True)
            if not discovery_rows:
                st.caption("No text-layer pages matched the simple discovery indicators.")

    if st.button("Run configured validation", type="primary", width="stretch"):
        st.session_state.pop("review_message", None)
        try:
            bundle = run_configured_validation(
                source_inputs=source_inputs,
                source_manifest=source_manifest,
                scope_manifest=scope_manifest,
                rule_config=rule_config,
                project_reference=project_reference.strip() or None,
                boq_input=boq_input,
                boq_rule_config=boq_rule_config,
                boq_integrity_rule_config=(
                    load_boq_rule(BOQ_INTEGRITY_RULE_PACK_PATH)
                    if boq_input and BOQ_INTEGRITY_RULE_PACK_PATH.exists()
                    else None
                ),
                span_rule_config=span_rule_config,
                coverage_rule_config=coverage_rule_config,
                presence_rule_config=presence_rule_config,
                count_rule_config=count_rule_config,
            )
            save_validation_bundle(DATABASE_PATH, bundle)
            st.session_state["active_run_id"] = bundle.run.run_id
            st.success(f"Validation saved. Run ID: {bundle.run.run_id}")
        except Exception as exc:
            st.error(f"Run could not be completed: {exc}")
            st.caption("If extraction or citation checks fail, the system must not report a finding.")

    run_id = st.session_state.get("active_run_id")
    if not run_id:
        return
    try:
        package = load_review_package(DATABASE_PATH, run_id)
    except Exception as exc:
        st.error(f"Could not load the saved run: {exc}")
        return

    selected_source_hashes = {
        source.file_hash for source, _ in source_inputs.values()
    }
    if boq_input is not None:
        selected_source_hashes.add(boq_input[0].file_hash)
    saved_source_hashes = {
        item["file_hash"] for item in package["source_files"]
    }
    if (
        selected_source_hashes != saved_source_hashes
        or package["run"]["rule_pack_version"] != scope_manifest.get("rule_pack_version")
    ):
        st.info(
            "The selected saved result belongs to a different source set or rule pack. "
            "Run validation again to review the currently selected files."
        )
        return

    _render_run(package, content_by_source, source_manifest, scope_manifest)


def _apply_workbench_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
            --dpr-ink: #1f2925;
            --dpr-secondary: #53615a;
            --dpr-muted: #69766e;
            --dpr-page: #f5f6f4;
            --dpr-surface: #ffffff;
            --dpr-line: #dce2dd;
            --dpr-accent: #185c45;
            --dpr-accent-hover: #124633;
            --dpr-pass: #27825b;
            --dpr-finding: #b65e35;
            --dpr-na: #89948e;
        }
        .stApp { background: var(--dpr-page); color: var(--dpr-ink); }
        [data-testid="stHeader"] { background: transparent; }
        [data-testid="stMainBlockContainer"] {
            max-width: 1480px;
            padding-top: 28px;
            padding-bottom: 48px;
        }
        h1, h2, h3 { color: var(--dpr-ink); letter-spacing: -0.015em; }
        ::selection { background: #d5e8dc; color: #173b2c; }
        h1 { font-weight: 600; }
        [data-testid="stMetric"] {
            background: var(--dpr-surface);
            border: 1px solid var(--dpr-line);
            border-radius: 12px;
            padding: 16px 20px;
        }
        [data-testid="stMetricLabel"] { color: var(--dpr-secondary); }
        [data-testid="stMetricValue"] {
            color: var(--dpr-accent);
            font-variant-numeric: tabular-nums;
        }
        [data-testid="stDataFrame"] { font-variant-numeric: tabular-nums; }
        .stButton > button {
            min-height: 40px;
            border-radius: 8px;
            transition: color 140ms ease, background-color 140ms ease, border-color 140ms ease;
        }
        .stButton > button[kind="primary"],
        [data-testid="stBaseButton-primary"] {
            background: var(--dpr-accent);
            border-color: var(--dpr-accent);
        }
        .stButton > button[kind="primary"]:hover,
        [data-testid="stBaseButton-primary"]:hover {
            background: var(--dpr-accent-hover);
            border-color: var(--dpr-accent-hover);
        }
        [data-testid="stTabs"] button[role="tab"] { padding: 8px 16px; }
        [data-testid="stFileUploaderDropzone"] {
            background: #ffffff;
            border: 1px dashed #c7d3cb;
            border-radius: 10px;
        }
        [data-testid="stAlert"] { border-radius: 10px; }
        [data-testid="stDataFrame"] {
            border: 1px solid var(--dpr-line);
            border-radius: 10px;
            overflow: hidden;
        }
        [data-testid="stExpander"] {
            background: var(--dpr-surface);
            border: 1px solid var(--dpr-line);
            border-radius: 10px;
        }
        hr { border-color: var(--dpr-line); }

        /* Product header */
        .dpr-head { display: flex; align-items: center; gap: 14px; margin-bottom: 4px; }
        .dpr-mark {
            width: 40px; height: 40px; border-radius: 10px; flex: none;
            background: var(--dpr-accent); display: flex; align-items: center;
            justify-content: center;
        }
        .dpr-mark svg { display: block; }
        .dpr-title { font-size: 28px; font-weight: 600; letter-spacing: -0.02em; color: var(--dpr-ink); line-height: 1.15; }
        .dpr-sub { font-size: 14px; color: var(--dpr-secondary); margin-top: 2px; }

        /* Workflow strip — how the tool reads */
        .dpr-flow {
            display: flex; gap: 0; margin: 12px 0 4px; border: 1px solid var(--dpr-line);
            border-radius: 12px; background: var(--dpr-surface); overflow: hidden;
        }
        .dpr-step {
            flex: 1; padding: 12px 16px; border-right: 1px solid var(--dpr-line);
            font-size: 13px; color: var(--dpr-secondary); line-height: 1.45;
        }
        .dpr-step:last-child { border-right: none; }
        .dpr-step b {
            display: block; font-weight: 600; color: var(--dpr-ink);
            font-size: 13px; margin-bottom: 2px;
        }
        .dpr-step .n {
            display: inline-block; width: 18px; height: 18px; line-height: 18px;
            text-align: center; border-radius: 50%; background: var(--dpr-accent);
            color: #fff; font-size: 11px; font-weight: 600; margin-right: 6px;
            font-variant-numeric: tabular-nums;
        }

        /* Outcome legend + chips — the citation signature */
        .dpr-legend { display: flex; gap: 20px; margin: 4px 0 16px; font-size: 13px; color: var(--dpr-secondary); flex-wrap: wrap; }
        .dpr-legend .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; }
        .dpr-legend .dot-pass { background: var(--dpr-pass); }
        .dpr-legend .dot-finding { background: var(--dpr-finding); }
        .dpr-legend .dot-na { background: var(--dpr-na); }

        .dpr-chip {
            display: inline-block; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
            font-size: 12px; line-height: 1; padding: 5px 8px; border-radius: 6px;
            background: #eef2ef; color: var(--dpr-ink); border: 1px solid var(--dpr-line);
            margin: 2px 4px 2px 0; font-variant-numeric: tabular-nums;
        }
        .dpr-chip-major { background: #f7ece4; border-color: #e3c4ab; color: #8a441f; }
        .dpr-chip-pending { background: #f0f1ef; color: var(--dpr-secondary); }
        .dpr-chip-pass { background: #e6f2ec; border-color: #bcd9ca; color: var(--dpr-accent); }

        /* Finding card */
        .dpr-finding {
            background: var(--dpr-surface); border: 1px solid var(--dpr-line);
            border-left: 3px solid var(--dpr-finding); border-radius: 10px;
            padding: 14px 18px; margin: 8px 0 12px;
        }
        .dpr-finding .summary { font-weight: 600; font-size: 15px; color: var(--dpr-ink); margin-bottom: 6px; }
        .dpr-finding .meta { font-size: 13px; color: var(--dpr-secondary); }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _outcome_chip(outcome: str) -> str:
    cls = {
        "PASS": "dpr-chip-pass",
        "FINDING": "dpr-chip-major",
        "NOT_ASSESSED": "dpr-chip-pending",
    }.get(outcome, "dpr-chip-pending")
    return f'<span class="dpr-chip {cls}">{outcome}</span>'


def _severity_chip(severity: str) -> str:
    cls = "dpr-chip-major" if severity in {"Critical", "Major"} else "dpr-chip-pending"
    return f'<span class="dpr-chip {cls}">{severity}</span>'


def _escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _cite_chip(text: str) -> str:
    return f'<span class="dpr-chip">{_escape_html(text)}</span>'


def _render_run(
    package: dict,
    content_by_source: dict[str, bytes],
    source_manifest: dict,
    scope_manifest: dict,
) -> None:
    run = package["run"]
    results = package["check_results"]
    findings = package["findings"]
    evidence_records = package["evidence"]
    result_by_id = {result["result_id"]: result for result in results}
    finding_by_id = {finding["finding_id"]: finding for finding in findings}
    evidence_by_id = {item["evidence_id"]: item for item in evidence_records}
    source_by_id = {item["source_file_id"]: item for item in package["source_files"]}
    manifest_by_hash = {
        item["sha256"]
        for item in source_manifest.get("sources", []) + source_manifest.get("inventory", [])
    }
    evidence_models = {
        item["evidence_id"]: Evidence(
            evidence_id=item["evidence_id"],
            evidence_hash=item["evidence_hash"],
            source_file_id=item["source_file_id"],
            page=item["page"],
            locator=item["locator"],
            raw_value=item["raw_value"],
            normalized_value=item["normalized_value"],
            unit=item["unit"],
            extraction_method=item["extraction_method"],
            extraction_quality=item["extraction_quality"],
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
        for item in evidence_records
    }

    st.divider()
    st.subheader("3 · Review this run")
    st.caption(
        f"Run {run['run_id']} · {run['timestamp']} · rule pack {run['rule_pack_version']} · "
        f"severity policy {run['severity_policy_version']} · "
        f"{len(package['source_files'])} source files · Machine-generated for officer review"
    )
    profile = run.get("profile") or {}
    if profile:
        st.caption(
            "Pipeline profile: "
            f"{profile.get('source_pages', '?')} source pages · "
            f"{profile.get('tables_extracted', '?')} tables · "
            f"{profile.get('rows_extracted', '?')} rows extracted in "
            f"{profile.get('extraction_seconds', '?')}s · "
            f"matching {profile.get('matching_seconds', '?')}s · "
            f"coverage+counts {profile.get('coverage_seconds', '?')}s · "
            f"BOQ {profile.get('boq_seconds', '?')}s · "
            f"total {profile.get('total_seconds', '?')}s"
        )
    review_message = st.session_state.get("review_message")
    if review_message:
        st.success(review_message)

    counts = {name: 0 for name in ("PASS", "FINDING", "NOT_ASSESSED")}
    for result in results:
        counts[result["outcome"]] = counts.get(result["outcome"], 0) + 1

    st.sidebar.subheader("Run filters")
    filter_rules = st.sidebar.multiselect(
        "Rules", sorted({r["check_id"] for r in results}), key="flt_rules"
    )
    filter_outcomes = st.sidebar.multiselect(
        "Outcomes", ["PASS", "FINDING", "NOT_ASSESSED"], key="flt_outcomes"
    )
    filter_severities = st.sidebar.multiselect(
        "Severities",
        sorted({f["severity"] for f in findings}),
        key="flt_severities",
    )
    filters = {
        "rules": set(filter_rules),
        "outcomes": set(filter_outcomes),
        "severities": set(filter_severities),
    }
    filtering = any(filters.values())
    if filtering:
        st.sidebar.caption("Filtered views show 'Filtered: X of Y' counts.")

    finding_by_result_id = {
        finding["result_id"]: finding for finding in findings
    }

    def _result_visible(result: dict) -> bool:
        if filters["rules"] and result["check_id"] not in filters["rules"]:
            return False
        if filters["outcomes"] and result["outcome"] not in filters["outcomes"]:
            return False
        if filters["severities"]:
            finding = finding_by_result_id.get(result["result_id"])
            if not finding or finding["severity"] not in filters["severities"]:
                return False
        return True

    def _finding_visible(finding: dict) -> bool:
        result = result_by_id.get(finding["result_id"], {})
        if filters["rules"] and result.get("check_id") not in filters["rules"]:
            return False
        if filters["outcomes"] and result.get("outcome") not in filters["outcomes"]:
            return False
        if filters["severities"] and finding["severity"] not in filters["severities"]:
            return False
        return True

    (
        overview_tab,
        evidence_tab,
        deviation_tab,
        scan_tab,
        copilot_tab,
        review_tab,
        package_tab,
        portfolio_tab,
    ) = st.tabs(
        [
            "Overview", "Explore evidence", "Deviation Intelligence",
            "Drawing scan", "Copilot", "Officer review", "Export package",
            "Portfolio",
        ]
    )
    with overview_tab:
        _render_overview(
            package,
            results,
            counts,
            scope_manifest,
            result_visible=_result_visible if filtering else None,
            total_results=len(results),
        )
    with evidence_tab:
        _render_evidence_tab(
            package,
            results,
            result_by_id,
            evidence_by_id,
            evidence_models,
            source_by_id,
            content_by_source,
            run,
        )
    with deviation_tab:
        _render_deviation_tab(package, scope_manifest)
    with review_tab:
        visible_findings = (
            [f for f in findings if _finding_visible(f)]
            if filtering
            else findings
        )
        if filtering:
            st.caption(f"Filtered: {len(visible_findings)} of {len(findings)} findings")
        _render_findings_tab(
            visible_findings,
            finding_by_id,
            result_by_id,
            evidence_by_id,
            evidence_models,
            source_by_id,
            content_by_source,
            package,
        )
    with scan_tab:
        _render_drawing_scan_tab()
    with copilot_tab:
        _render_copilot_tab(
            package["run"]["run_id"],
            results,
            findings,
            evidence_by_id,
            result_by_id,
            source_by_id,
        )
    with package_tab:
        _render_package_tab(package, manifest_by_hash, scope_manifest)
    with portfolio_tab:
        _render_portfolio_tab()


@st.cache_data(show_spinner=False, ttl=3600)
def _narrated(
    run_id: str,
    task: str,
    deterministic_text: str,
    context_json: str,
    provider_key: str,
) -> dict:
    """Narrate once per (run, task, provider) — LLM latency must not
    block every rerender of the tab."""
    package = load_review_package(DATABASE_PATH, run_id)
    scope = load_yaml(SCOPE_MANIFEST_PATH)
    agent = DeviationAgent(package, scope)
    text, badge, problems = agent.narrate(
        task, deterministic_text, json.loads(context_json)
    )
    return {"text": text, "badge": badge, "problems": problems}


def _provider_key() -> str:
    try:
        from dpr_trace.llm.providers import get_provider

        provider, _ = get_provider()
        return f"{provider.name}:{provider.model}"
    except Exception:
        return "deterministic:templates"


def _render_llm_sidebar() -> None:
    """Persistent narration status — the same card on every tab and state.

    Always discloses who writes narration text; a deterministic fallback
    shows its reason, never pretends to be an LLM.
    """
    status = llm_status()
    st.sidebar.subheader("LLM status")
    if status["mode"] == "llm":
        st.sidebar.success("LLM narration — verified against evidence")
    else:
        st.sidebar.info("Deterministic narration")
    st.sidebar.caption(
        f"Provider: {status['provider']} · Model: {status['model']} · "
        f"Key: {'present' if status['key_present'] else 'missing'}"
    )
    if status["error"]:
        st.sidebar.caption(f"Reason: {status['error']}")
    with st.sidebar.expander("Test LLM — raw vs verified", expanded=False):
        st.caption(
            "Runs one live narration on the current run's computed "
            "grouping, then shows the verifier result. Proof that the LLM "
            "only rephrases."
        )
        run_id = st.session_state.get("active_run_id")
        if not run_id:
            st.caption("No run yet — run validation or select a saved run.")
        elif st.button("Test LLM", key="llm_test_button"):
            try:
                package = load_review_package(DATABASE_PATH, run_id)
                scope = load_yaml(SCOPE_MANIFEST_PATH)
                analysis = analyze_deviation(package, scope)
                result = narrator.narrate_deviation_brief(analysis)
            except Exception as exc:
                st.error(f"Test narration failed: {exc}")
                return
            st.caption(result["badge"])
            st.markdown("**Raw LLM output**")
            st.code(result["raw"] or "(no LLM call — deterministic provider)")
            st.markdown("**Verified output**")
            st.write(result["text"])
            st.markdown("**Blocked claims**")
            if result["blocked_claims"]:
                for claim in result["blocked_claims"]:
                    st.write(f"- {claim}")
            else:
                st.write("none")


@st.cache_data(show_spinner=False, ttl=3600)
def _surface_narration(
    run_id: str,
    surface: str,
    payload_json: str,
    provider_key: str,
) -> dict:
    """One verified narration per (run, surface, payload, provider).

    Cached so LLM latency is paid once per run, not on every rerender.
    """
    package = load_review_package(DATABASE_PATH, run_id)
    scope = load_yaml(SCOPE_MANIFEST_PATH)
    payload = json.loads(payload_json)
    if surface == "deviation_brief":
        analysis = analyze_deviation(package, scope)
        return narrator.narrate_deviation_brief(analysis)
    if surface == "fix_preview":
        analysis = analyze_deviation(package, scope)
        group = next(
            (g for g in analysis["groups"] if g["key"] == payload["group_key"]),
            None,
        )
        if group is None:
            return {"text": "", "raw": None, "blocked_claims": [], "badge": "", "used_llm": False}
        return narrator.narrate_fix_preview(group)
    if surface == "copilot":
        return narrator.answer_question(
            payload["question"], payload["chunks"], payload["fallback"]
        )
    return {"text": "", "raw": None, "blocked_claims": [], "badge": "", "used_llm": False}


def _render_deviation_tab(package: dict, scope_manifest: dict) -> None:
    st.caption(
        "Findings grouped into systemic patterns, scored by document and "
        "ordered into a fix list. Every narration is verified against the "
        "run's evidence — a claim without citation is blocked."
    )
    analysis = analyze_deviation(package, scope_manifest)
    run_id = package["run"]["run_id"]
    provider_key = _provider_key()

    brief_result = _surface_narration(
        run_id, "deviation_brief", "{}", provider_key
    )
    st.subheader("Executive brief")
    narration_view = st.radio(
        "Narration view",
        ["Verified", "Raw LLM output"],
        horizontal=True,
        key="dev_brief_view",
    )
    show_raw = narration_view == "Raw LLM output" and brief_result.get("raw")
    brief_text = brief_result["raw"] if show_raw else brief_result["text"]
    st.markdown(
        f'<div class="dpr-finding" style="border-left-color: var(--dpr-accent)">'
        f"{_escape_html(brief_text)}</div>",
        unsafe_allow_html=True,
    )
    blocked = brief_result["blocked_claims"]
    st.caption(
        brief_result["badge"]
        + (f" · blocked claims: {len(blocked)}" if blocked else "")
    )
    if blocked:
        with st.expander(
            "Verifier blocked claims — stripped before display", expanded=False
        ):
            for claim in blocked:
                st.write(f"- {claim}")

    if not analysis["groups"]:
        st.info("No findings in this run — nothing to group.")
        return

    verdict = _narrated(
        run_id,
        "verdict",
        analysis["verdict"],
        json.dumps(
            {"verdict": analysis["verdict"], "score": analysis["score"]},
            default=str,
        ),
        provider_key,
    )
    verdict_text, verdict_badge, problems = (
        verdict["text"],
        verdict["badge"],
        verdict["problems"],
    )
    st.subheader("Where this DPR is failing")
    st.markdown(f"**{_escape_html(verdict_text)}**")
    st.caption(verdict_badge)
    if problems:
        with st.expander("Verifier blocked a draft — problems found"):
            st.json(problems)

    patterns_col, score_col = st.columns([1.15, 0.85], gap="large")
    with patterns_col:
        st.markdown("**Systemic patterns**")
        for index, group in enumerate(analysis["groups"]):
            chips = "".join(
                _cite_chip(fid) for fid in group["finding_ids"]
            )
            sev = "/".join(group["severities"])
            internal_note = ""
            for conflict in group["internal_conflicts"]:
                internal_note += (
                    '<div class="dpr-finding-body"><b>Internal contradiction '
                    "in one document:</b> "
                    f"{_escape_html(str(conflict['declared_display']))} declares "
                    f"{conflict['declared_total']} but its own detail rows "
                    f"count {conflict['detail_count']}.</div>"
                )
            st.markdown(
                f'<div class="dpr-finding">'
                f'<div class="dpr-finding-head">'
                f'<span class="dpr-chip dpr-sev">{group["priority"]}</span> '
                f"<b>{_escape_html(group['label'])}</b> — {group['count']} finding(s)"
                f"</div>"
                f'<div class="dpr-finding-body">{_escape_html(group["example_summary"])}</div>'
                + internal_note
                + f'<div class="dpr-finding-body"><b>Fix:</b> {_escape_html(group["fix_text"])}</div>'
                f'<div class="dpr-finding-body"><b>So what:</b> {_escape_html(group["impact_line"])}</div>'
                f'<div class="dpr-finding-meta">rules {", ".join(group["rules"])} · '
                f"severity {sev} · findings {chips}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            if group["fix_preview"]:
                with st.expander(
                    f"Fix preview — {group['label']}", expanded=False
                ):
                    st.caption(
                        "Before/after computed from cited evidence. Where two "
                        "values disagree both options are shown — the tool "
                        "never picks the governing document."
                    )
                    preview_narration = _surface_narration(
                        run_id,
                        "fix_preview",
                        json.dumps({"group_key": group["key"]}),
                        provider_key,
                    )
                    if preview_narration["text"]:
                        st.write(preview_narration["text"])
                        st.caption(preview_narration["badge"])
                    st.dataframe(
                        pd.DataFrame(group["fix_preview"]),
                        width="stretch", hide_index=True,
                    )
    with score_col:
        st.markdown("**Concentration score**")
        score = analysis["score"]
        if score["per_source"]:
            st.markdown("Findings per document")
            st.dataframe(
                pd.DataFrame(
                    [{"Document": k, "Findings involved": v}
                     for k, v in score["per_source"].items()]
                ),
                width="stretch", hide_index=True,
            )
        if score["per_table"]:
            st.markdown("Findings per table")
            st.dataframe(
                pd.DataFrame(
                    [{"Table": k, "Findings": v}
                     for k, v in score["per_table"].items()]
                ),
                width="stretch", hide_index=True,
            )
        if score["per_rule"]:
            st.markdown("Findings per check")
            st.dataframe(
                pd.DataFrame(
                    [{"Check": k, "Findings": v}
                     for k, v in score["per_rule"].items()]
                ),
                width="stretch", hide_index=True,
            )

    st.subheader("Fix order")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Priority": g["priority"],
                    "Pattern": g["label"],
                    "Findings": g["count"],
                    "Concrete fix": g["fix_text"],
                }
                for g in analysis["groups"]
            ]
        ),
        width="stretch",
        hide_index=True,
    )
    with st.expander("Clause lookup — R-CODE-01 remains ABSTAINED"):
        clause_path = PROJECT_DIR / "clauses" / "irc_sample_20.json"
        if not clause_path.exists():
            st.caption(
                "Keyword lookup over a curated corpus, not semantic RAG. "
                "No clause corpus is loaded — the retrieval path is ready "
                "but the corpus is absent."
            )
            st.info("No clause corpus loaded — retrieval path ready, corpus absent.")
        else:
            corpus = json.loads(clause_path.read_text(encoding="utf-8"))
            st.caption(
                "Keyword lookup over a curated corpus, not semantic RAG — "
                f"{len(corpus.get('clauses', []))} clauses matched on "
                "impact-type keywords. No exact clause text with version "
                "exists in the cited sources, so the clause check cannot "
                "confirm or fail compliance; entries are publication "
                "metadata for the officer."
            )
            query_tokens = {
                token
                for group in analysis["groups"]
                for token in (
                    group["label"] + " " + " ".join(group["rules"])
                ).lower().split()
            }
            domain_terms = {
                "bridge", "culvert", "intersection", "interchange",
                "design", "project", "specification", "report",
            }
            scored = []
            for clause in corpus.get("clauses", []):
                haystack = (
                    clause["title"] + " " + clause["summary"]
                ).lower()
                score = sum(
                    1 for token in query_tokens & domain_terms if token in haystack
                )
                scored.append((score, clause))
            ranked = [c for s, c in sorted(scored, key=lambda t: -t[0]) if s > 0]
            for clause in (ranked or [c for _, c in scored][:3])[:3]:
                st.markdown(
                    f"**{clause['clause_id']}** — {clause['title']}  \n"
                    f"{clause['summary']} "
                    f"<span class='dpr-chip'>{_escape_html(clause['source'])}</span>",
                    unsafe_allow_html=True,
                )
            st.caption(f"Corpus: {corpus.get('corpus_version', 'unversioned')}")

    with st.expander("Raw deviation analysis (audit view)"):
        st.json(analysis)


def _render_portfolio_tab() -> None:
    st.caption(
        "Batch validation summaries produced by scripts/batch_validate.py. "
        "Synthetic projects are labelled and never mixed with real runs."
    )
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
                rows.append({
                    "Project": item.get("project", "?"),
                    "Mode": "—", "Run": "—", "Checks": "FAILED",
                    "PASS": "—", "Findings": "—", "Not assessed": "—",
                })
                continue
            counts = item.get("counts") or {}
            project_name = item.get("project", "?")
            marker = PROJECT_DIR / project_name / "SYNTHETIC-ONLY.txt"
            synthetic = marker.exists() or "synthetic" in project_name.lower()
            rows.append({
                "Project": project_name,
                "Mode": "SYNTHETIC" if synthetic else "sample",
                "Run": str(item.get("run_id", ""))[:12],
                "Checks": sum(counts.values()) if counts else "—",
                "PASS": counts.get("PASS", "—"),
                "Findings": counts.get("FINDING", "—"),
                "Not assessed": counts.get("NOT_ASSESSED", "—"),
            })
    if not rows:
        st.info(
            "No portfolio summaries yet. Run scripts/batch_validate.py against "
            "two project directories to populate this view."
        )
        return
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def _render_drawing_scan_tab() -> None:
    st.caption(
        "Drawing triage — finds annotation regions on drawing pages (GADs, TCS "
        "sheets, plan and profile) so the officer knows what needs a human read. "
        "It does not read dimensions; graphic-only regions stay for officer "
        "review. No compliance verdict is derived from drawings."
    )
    upload = st.file_uploader(
        "Drawing PDF", type=["pdf"], key="drawing_scan_upload"
    )
    if upload is None:
        st.info("Upload a drawing PDF (for example a GAD or TCS sheet) to scan.")
        return
    import fitz  # noqa: PLC0415
    from dpr_trace.adapters.drawing_scan import scan_drawing_page  # noqa: PLC0415

    content = upload.getvalue()
    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        st.error(f"Could not open PDF: {exc}")
        return
    page_number = st.number_input(
        "Page", min_value=1, max_value=document.page_count, value=1, step=1,
        key="drawing_scan_page",
    )
    dpi = st.select_slider("Render DPI", options=[110, 150, 200], value=150)
    if not st.button("Scan page", key="drawing_scan_button"):
        return
    with st.spinner("Scanning drawing page…"):
        scan = scan_drawing_page(document, int(page_number), dpi=dpi)
    stats = scan.stats
    metrics = st.columns(5)
    metrics[0].metric("Annotation regions", stats["annotation_regions"])
    metrics[1].metric("Text regions", stats["text_regions"])
    metrics[2].metric("Dimension annotations", stats["dimension_annotations"])
    metrics[3].metric("Graphic-only regions", stats["graphic_regions_without_text"])
    metrics[4].metric("Text layer", "Yes" if stats["text_layer_present"] else "No")
    if not stats["text_layer_present"]:
        st.warning(
            "No embedded text layer on this page — regions cannot be classified "
            "from text. The experimental OCR path below can be tried, but its "
            "output is provisional and never auto-confirmed."
        )
    st.image(scan.image_png, caption=f"Page {page_number} — orange = dimension-like text, green = text region, red = graphic-only region")
    with st.expander("OCR this page (experimental, quality-gated LOW)"):
        from dpr_trace.ocr import ocr_available, ocr_crop  # noqa: PLC0415

        available, availability_reason = ocr_available()
        if not available:
            st.info(
                f"OCR not installed on this machine — {availability_reason}. "
                "Install Tesseract to enable; the stub abstains honestly "
                "rather than guessing."
            )
        else:
            st.caption(
                "Reads the rendered page with Tesseract. OCR text is "
                "provisional: it is stored at quality LOW and cannot confirm "
                "any value until an officer accepts it."
            )
            if st.button("Run OCR on this page", key="drawing_ocr_button"):
                import tempfile  # noqa: PLC0415

                with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
                    tmp.write(scan.image_png)
                    tmp.flush()
                    result = ocr_crop(tmp.name)
                if result["status"] == "OCR_COMPLETE":
                    st.warning(f"NOT ASSESSED — {result['reason']}")
                    st.write(
                        f"Confidence: {result['confidence']} · "
                        f"quality: {result['quality']} (provisional)"
                    )
                    st.text_area(
                        "OCR text (unverified)", result["text"], height=140
                    )
                else:
                    st.info(f"NOT ASSESSED — {result['reason']}")
    if stats["dimension_strings"]:
        st.subheader("Dimension-like annotations detected")
        st.caption("Cited from the embedded text layer; not independently verified.")
        st.dataframe(
            [{"#": i + 1, "Annotation": item["text"]} for i, item in enumerate(stats["dimension_strings"])],
            width="stretch", hide_index=True,
        )


def _render_copilot_tab(
    run_id: str,
    results: list[dict],
    findings: list[dict],
    evidence_by_id: dict[str, dict],
    result_by_id: dict[str, dict],
    source_by_id: dict[str, dict],
) -> None:
    st.caption(
        "Bounded copilot — answers only from this run's cited evidence and "
        "check results. Retrieval is deterministic; an LLM may rephrase "
        "the answer, verified against the same evidence. If the run "
        "contains no matching record it says so; it never invents an "
        "answer."
    )
    suggestions = [
        "Show me all findings",
        "What is the declared count conflict?",
        "What is the BOQ stated-total error?",
        "What are the systemic patterns?",
        "Which structures are unmatched between the documents?",
        "Show chainage conflicts",
        "What is not assessed and why?",
    ]
    picked = st.selectbox("Try a suggested question", [""] + suggestions, index=0)
    question = st.text_input(
        "Ask about this run",
        value=picked,
        placeholder="e.g. Which minor intersections are missing from the Main Report?",
    )
    if not question.strip():
        return
    response = answer_question(
        question, results, findings, evidence_by_id, result_by_id, source_by_id
    )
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
    if chunks and llm_status()["mode"] == "llm":
        llm_answer = _surface_narration(
            run_id,
            "copilot",
            json.dumps(
                {
                    "question": question,
                    "chunks": chunks,
                    "fallback": response["answer"],
                },
                default=str,
            ),
            _provider_key(),
        )
        st.write(llm_answer["text"])
        st.caption(
            f"{llm_answer['badge']} · provider: {llm_answer['provider']} · "
            f"blocked claims: {len(llm_answer['blocked_claims'])}"
        )
        if llm_answer["blocked_claims"]:
            with st.expander("Blocked claims removed by the verifier"):
                for claim in llm_answer["blocked_claims"]:
                    st.write(f"- {claim}")
        cited = [c for c in llm_answer.get("citations", []) if c]
        if cited:
            st.markdown(
                " ".join(
                    _cite_chip(
                        f"{citation['file']} · p.{citation['page']} · "
                        f"{citation['locator']}: {citation['value']}"
                    )
                    for citation in cited
                ),
                unsafe_allow_html=True,
            )
    else:
        st.write(response["answer"])
        if chunks:
            st.caption(
                "Deterministic copilot — "
                + str(llm_status().get("error") or "LLM narration off")
            )
    for entry in response["entries"]:
        with st.expander(f"{entry['label']} — {entry['text'][:110]}"):
            st.write(entry["text"])
            for citation in entry["citations"]:
                st.markdown(
                    _cite_chip(
                        f"{citation['file']} · p.{citation['page']} · "
                        f"{citation['locator']}: {citation['value']}"
                    ),
                    unsafe_allow_html=True,
                )
            if not entry["citations"]:
                st.caption("Cited via the linked check result.")


def _render_overview(
    package: dict,
    results: list[dict],
    counts: dict[str, int],
    scope_manifest: dict,
    result_visible=None,
    total_results: int | None = None,
) -> None:
    st.caption("Coverage is reported per check result. Not assessed means the check lacked its required inputs.")
    stats = run_stats(package, scope_manifest)
    metrics = st.columns(4)
    metrics[0].metric("Checks recorded", stats["real_checks"])
    metrics[1].metric("Pass", stats["pass"])
    metrics[2].metric("Findings", stats["finding"])
    metrics[3].metric("Not assessed", stats["not_assessed"])
    if stats["coverage_gaps"]:
        st.caption(
            f"+ {stats['gap_count']} coverage gap(s) reported separately, "
            "not counted as checks — a required corpus was absent: "
            + "; ".join(
                f"{gap['check_id']} ({gap['reason']})"
                for gap in stats["coverage_gaps"]
            )
        )
    st.markdown(
        '<div class="dpr-legend">'
        '<span><span class="dot dot-pass"></span><b>PASS</b> — both cited values agree</span>'
        '<span><span class="dot dot-finding"></span><b>FINDING</b> — cited values conflict, or a record is absent; opens to its evidence</span>'
        '<span><span class="dot dot-na"></span><b>NOT ASSESSED</b> — required input missing or a citation failed; abstained, never guessed</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    coverage_by_rule: dict[str, list[dict]] = {}
    for result in results:
        coverage_by_rule.setdefault(result["check_id"], []).append(result)
    coverage_rows = [
        {
            "Check": rule_id,
            "Pass": sum(item["outcome"] == "PASS" for item in group),
            "Finding": sum(item["outcome"] == "FINDING" for item in group),
            "Not assessed": sum(item["outcome"] == "NOT_ASSESSED" for item in group),
            "Coverage note": "; ".join(sorted({
                item.get("not_assessed_reason") or item.get("verdict_status")
                for item in group
                if item.get("not_assessed_reason") or item.get("verdict_status")
            })) or "Assessed",
        }
        for rule_id, group in sorted(coverage_by_rule.items())
    ]
    coverage_frame = pd.DataFrame(coverage_rows)
    coverage_table, coverage_chart = st.columns([1.05, 0.95], gap="large")
    with coverage_table:
        st.subheader("Check coverage")
        st.dataframe(coverage_frame, width="stretch", hide_index=True)
    with coverage_chart:
        st.subheader("Results by check")
        st.bar_chart(
            coverage_frame.set_index("Check")[
                ["Pass", "Finding", "Not assessed"]
            ],
            color=["#27825b", "#b65e35", "#89948e"],
            stack=True,
            height=280,
            width="stretch",
            alt="Stacked count of pass, finding and not assessed results for each check",
        )
    recon = build_reconciliation(package, scope_manifest)
    with st.expander(
        "Coverage reconciliation — where every extracted row went", expanded=False
    ):
        st.dataframe(
            pd.DataFrame(recon["stages"]),
            width="stretch",
            hide_index=True,
        )
        st.caption(
            "Checks are not rows: each matched pair feeds the chainage, span and "
            "presence comparisons, so check results outnumber pair inputs."
        )
        if recon["not_assessed"]:
            st.markdown("**Not assessed — named, none hidden**")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Rule": item["rule"],
                            "Summary": item["summary"],
                            "Reason": item["reason"],
                        }
                        for item in recon["not_assessed"]
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
        absence_rows = []
        result_by_id = {r["result_id"]: r for r in results}
        for finding in package.get("findings", []):
            if not finding["rule_id"].startswith("R-PR"):
                continue
            proof = absence_proof(
                finding,
                result_by_id.get(finding["result_id"], {}),
                package,
                scope_manifest,
            )
            if not proof:
                continue
            status = (
                f"found {proof['occurrences_in_counterpart']} row(s) — not absent"
                if proof["occurrences_in_counterpart"]
                else "0 occurrences in anchored scope"
            )
            absence_rows.append({
                "Missing record": proof["value"],
                "Present in": (
                    f"{proof['present_display']} "
                    f"({proof['present_count']} rows extracted)"
                ),
                "Searched": (
                    f"{proof['counterpart_display']} "
                    f"({proof['counterpart_count']} rows extracted)"
                ),
                "Result": status,
            })
        if absence_rows:
            st.markdown("**Absence proof — we show the search, not just the gap**")
            st.dataframe(
                pd.DataFrame(absence_rows), width="stretch", hide_index=True
            )
            st.caption(
                "Absence is relative to the anchored scope: every compared "
                "segment was extracted row-by-row before a record is called "
                "absent, and pages outside the configured segments were not "
                "searched. We show the search, not just the gap."
            )

    st.subheader("Results")
    if result_visible is not None:
        shown = [r for r in results if result_visible(r)]
        st.caption(f"Filtered: {len(shown)} of {total_results or len(results)} results")
    else:
        shown = results
    finding_by_result = {
        finding["result_id"]: finding for finding in package.get("findings", [])
    }
    st.dataframe(
        [
            {
                "Rule": f"{result['rule_id']} v{result['rule_version']}",
                "Outcome": result["outcome"],
                "Match": result.get("match_status") or "—",
                "Severity": (
                    finding_by_result.get(result["result_id"], {}).get("severity") or "—"
                ),
                "Impact": (
                    finding_by_result.get(result["result_id"], {}).get("impact_type") or "—"
                ),
                "Reason": result.get("not_assessed_reason") or "—",
                "Summary": result["summary"],
                "Evidence links": len(result.get("evidence_ids", [])),
            }
            for result in shown
        ],
        width="stretch",
        hide_index=True,
    )
    st.subheader("Run evidence at a glance")
    chart_a, chart_b = st.columns(2, gap="large")
    with chart_a:
        st.plotly_chart(viz.outcome_donut(package), width="stretch")
        st.plotly_chart(viz.findings_by_rule(package), width="stretch")
    with chart_b:
        st.plotly_chart(viz.findings_by_source(package), width="stretch")
        st.plotly_chart(viz.findings_by_table(package, scope_manifest), width="stretch")
    st.caption(
        f"Source: CheckRun {package['run']['run_id'][:12]}… · "
        f"{len(results)} results · all figures computed from the run ledger."
    )

    with st.expander("Run and source versions"):
        st.json({
            "run_id": package["run"]["run_id"],
            "timestamp": package["run"]["timestamp"],
            "application_version": package["run"]["app_version"],
            "rule_pack_version": package["run"]["rule_pack_version"],
            "severity_policy_version": package["run"]["severity_policy_version"],
            "source_files": [
                {
                    "file_name": item["file_name"],
                    "file_hash": item["file_hash"],
                    "page_count": item["page_count"],
                }
                for item in package["source_files"]
            ],
        })


def _render_evidence_tab(
    package: dict,
    results: list[dict],
    result_by_id: dict[str, dict],
    evidence_by_id: dict[str, dict],
    evidence_models: dict[str, Evidence],
    source_by_id: dict[str, dict],
    content_by_source: dict[str, bytes],
    run: dict,
) -> None:
    st.caption("Explore the route profile, filter source evidence, then open a check to inspect its citations.")

    chainage_evidence_ids = {
        evidence_id
        for result in results
        if result["check_id"] == "R-CH-01"
        and result["outcome"] in {"PASS", "FINDING"}
        for evidence_id in result.get("evidence_ids", [])
    }
    profile_rows = []
    for evidence_id in chainage_evidence_ids:
        item = evidence_by_id.get(evidence_id)
        if not item or item.get("normalized_value") is None or not item.get("row_id"):
            continue
        try:
            chainage_m = int(item["normalized_value"])
            sequence = int(item["row_id"])
        except (TypeError, ValueError):
            continue
        source_name = source_by_id.get(item["source_file_id"], {}).get("file_name", "Source")
        profile_rows.append({
            "Sequence": sequence,
            "Chainage (m)": chainage_m,
            "Source table": f"{Path(source_name).stem} · {item.get('table_id') or 'Table'}",
        })
    if profile_rows:
        st.subheader("Chainage profile")
        st.caption(
            "Each dot is a cited value positioned by source-row sequence. This view helps spot divergence; it does not confirm structure identity."
        )
        st.scatter_chart(
            pd.DataFrame(profile_rows),
            x="Sequence",
            y="Chainage (m)",
            color="Source table",
            height=280,
            width="stretch",
            alt="Cited chainage values by source table and row sequence",
        )

    selected_result_id = st.selectbox(
        "Select a check result",
        [result["result_id"] for result in results],
        format_func=lambda result_id: _result_label(
            result_by_id[result_id], evidence_by_id
        ),
    )
    selected_result = result_by_id[selected_result_id]
    st.caption(
        f"{selected_result['result_id']} · {selected_result['rule_id']} "
        f"v{selected_result['rule_version']} · {selected_result.get('match_status') or 'No match status'}"
    )
    with st.expander("Comparison details", expanded=False):
        st.json(selected_result["details"])

    linked = [
        evidence_by_id[evidence_id]
        for evidence_id in selected_result.get("evidence_ids", [])
        if evidence_id in evidence_by_id
    ]
    if linked:
        if len(linked) == 2:
            st.markdown("#### Evidence A  ↔  Evidence B")
        elif len(linked) == 3:
            st.markdown("#### Quantity  ×  Rate  →  Amount")
        else:
            st.markdown("#### Cited evidence")
        evidence_columns = st.columns(min(len(linked), 3))
        for index, item in enumerate(linked[:3]):
            label = (
                f"Evidence {('A', 'B')[index]}"
                if len(linked) == 2
                else f"Evidence {index + 1}"
            )
            with evidence_columns[index]:
                _render_evidence_item(
                    item,
                    label,
                    source_by_id,
                    evidence_models,
                    content_by_source,
                )
    elif selected_result.get("not_assessed_reason"):
        st.info(f"This check was not assessed: {selected_result['not_assessed_reason']}")
    else:
        st.caption("No source evidence was linked to this result.")

    st.subheader("Evidence register")
    all_evidence = package["evidence"]
    source_names = sorted({
        source_by_id.get(item["source_file_id"], {}).get("file_name", "")
        for item in all_evidence
    } - {""})
    quality_values = ["HIGH", "MEDIUM", "LOW"]
    source_filter, quality_filter = st.columns(2)
    with source_filter:
        selected_sources = st.multiselect(
            "Filter by source file",
            source_names,
            default=source_names,
            key=f"source_filter_{run['run_id']}",
        )
    with quality_filter:
        selected_quality = st.multiselect(
            "Filter by extraction quality",
            quality_values,
            default=quality_values,
            key=f"quality_filter_{run['run_id']}",
        )
    filtered_evidence = [
        item for item in all_evidence
        if source_by_id.get(item["source_file_id"], {}).get("file_name") in selected_sources
        and item["extraction_quality"] in selected_quality
    ]
    st.caption(f"Showing {len(filtered_evidence)} of {len(all_evidence)} evidence records")
    st.subheader("Search this run's extracted evidence")
    search_query = st.text_input(
        "Search this run's extracted evidence",
        placeholder="Chainage, structure wording, or source locator",
        label_visibility="collapsed",
    )
    if search_query.strip():
        try:
            search_rows = search_evidence(
                DATABASE_PATH, search_query, run_id=run["run_id"]
            )
            st.dataframe(
                [
                    {
                        "Evidence ID": item["evidence_id"],
                        "Source": source_by_id.get(item["source_file_id"], {}).get("file_name", ""),
                        "Page / sheet": (
                            f"{item['worksheet_name']}!{item['cell_ref']}"
                            if item.get("worksheet_name")
                            else str(item["page"])
                        ),
                        "Source locator": item["locator"],
                        "Raw value": item["raw_value"],
                        "Snippet": item.get("snippet_text"),
                    }
                    for item in search_rows
                ],
                width="stretch",
                hide_index=True,
            )
            if not search_rows:
                st.caption("No evidence matched this search in the current run.")
        except Exception as exc:
            st.warning(f"Evidence search is unavailable: {exc}")

    with st.expander(f"Filtered evidence details · {len(filtered_evidence)} records"):
        st.dataframe(
            [
                {
                    "Source": source_by_id.get(item["source_file_id"], {}).get("file_name", ""),
                    "Page / sheet": (
                        f"{item['worksheet_name']}!{item['cell_ref']}"
                        if item.get("worksheet_name")
                        else str(item["page"])
                    ),
                    "Locator": item["locator"],
                    "Table": item.get("table_id"),
                    "Row": item.get("row_id"),
                    "Raw value": item["raw_value"],
                    "Normalized": f"{item['normalized_value']} {item.get('unit') or ''}".strip(),
                    "Method": item["extraction_method"],
                    "Quality": item["extraction_quality"],
                    "Quality reason": item["quality_reason"],
                }
                for item in filtered_evidence
            ],
            width="stretch",
            hide_index=True,
        )


def _render_evidence_item(
    item: dict,
    label: str,
    source_by_id: dict[str, dict],
    evidence_models: dict[str, Evidence],
    content_by_source: dict[str, bytes],
) -> None:
    source_id = item["source_file_id"]
    source = source_by_id.get(source_id, {})
    with st.container(border=True):
        st.markdown(f"**{label}**")
        if item.get("worksheet_name"):
            location = f"{item['worksheet_name']}!{item['cell_ref']}"
        else:
            location = f"p.{item['page']} · {item['locator']}"
        st.write(source.get("file_name", source_id))
        st.markdown(_cite_chip(location), unsafe_allow_html=True)
        st.write(
            f"Raw value: {item['raw_value']}  ·  Normalized: "
            f"{item['normalized_value']} {item.get('unit') or ''}".rstrip()
        )
        st.caption(
            f"{item['extraction_quality']} · {item['extraction_method']} · "
            f"{item['quality_reason']}"
        )
        if item.get("snippet_text"):
            st.code(item["snippet_text"], language=None)
        content = content_by_source.get(source_id)
        if content and not item.get("worksheet_name"):
            try:
                st.image(
                    render_evidence_crop(content, evidence_models[item["evidence_id"]]),
                    caption="Source row crop · cited value outlined",
                    width="stretch",
                )
            except Exception as exc:
                st.warning(f"Evidence crop could not be rendered: {exc}")
        elif item.get("worksheet_name"):
            st.caption(f"Workbook cell · formula: {item.get('formula_text') or 'constant value'}")
        else:
            st.warning("Re-upload this PDF to preview the source crop.")
        st.caption(f"Evidence ID · {item['evidence_id']}")


def _render_findings_tab(
    findings: list[dict],
    finding_by_id: dict[str, dict],
    result_by_id: dict[str, dict],
    evidence_by_id: dict[str, dict],
    evidence_models: dict[str, Evidence],
    source_by_id: dict[str, dict],
    content_by_source: dict[str, bytes],
    package: dict,
) -> None:
    st.caption("Machine-generated observations require officer review. The system does not choose which conflicting source governs.")
    if not findings:
        st.success("No findings in this run. Assessed PASS results remain available in Overview and Evidence.")
        return

    st.subheader(f"Findings for officer review · {len(findings)}")
    selected_finding_id = st.selectbox(
        "Select a finding",
        [finding["finding_id"] for finding in findings],
        format_func=lambda finding_id: _finding_label(
            finding_by_id[finding_id],
            result_by_id[finding_by_id[finding_id]["result_id"]],
            evidence_by_id,
        ),
    )
    selected_finding = finding_by_id[selected_finding_id]
    result = result_by_id[selected_finding["result_id"]]
    st.markdown(
        f'<div class="dpr-finding">'
        f'<div class="summary">{result["summary"]}</div>'
        f'<div class="meta">'
        f'{_severity_chip(selected_finding["severity"])} '
        f'{_cite_chip(selected_finding["impact_type"])} '
        f'{_cite_chip("Review: " + selected_finding["review_status"])}'
        f'</div></div>',
        unsafe_allow_html=True,
    )
    st.write(f"Suggested action: {selected_finding['suggested_action']}")
    linked_for_observation = [
        evidence_by_id[evidence_id]
        for evidence_id in result.get("evidence_ids", [])
        if evidence_id in evidence_by_id
    ]
    observation = draft_observation(
        selected_finding, result, linked_for_observation, source_by_id
    )
    with st.expander("Draft observation (template-assembled from cited evidence)", expanded=True):
        st.write(observation["observation_text"])
        st.caption(observation["draft_basis"])
    if selected_finding.get("match_status") == "CANDIDATE_MATCH":
        st.warning(
            "Candidate match. Confirm structure identity before resolving this comparison."
        )

    linked = [
        evidence_by_id[evidence_id]
        for evidence_id in result.get("evidence_ids", [])
        if evidence_id in evidence_by_id
    ]
    if linked:
        st.markdown("#### Finding evidence")
        evidence_columns = st.columns(min(len(linked), 3))
        for index, item in enumerate(linked[:3]):
            label = (
                f"Evidence {('A', 'B')[index]}"
                if len(linked) == 2
                else f"Evidence {index + 1}"
            )
            with evidence_columns[index]:
                _render_evidence_item(
                    item,
                    label,
                    source_by_id,
                    evidence_models,
                    content_by_source,
                )

    details = result.get("details") or {}
    declared = details.get("declared") or []
    detail_counts = details.get("detail_counts_by_role") or {}
    internal_conflicts = [
        d for d in declared
        if d.get("role") in detail_counts
        and d.get("declared_total") is not None
        and int(d["declared_total"]) != int(detail_counts[d["role"]])
    ]
    if declared and detail_counts:
        st.markdown("#### Declared totals vs the pipeline's own row counts")
        st.caption(
            "Each card is one count statement or one detail-table row count "
            "from the same run — all cited, none interpreted."
        )
        count_columns = st.columns(len(declared) + len(detail_counts))
        for index, entry in enumerate(declared):
            with count_columns[index]:
                conflict = entry in internal_conflicts
                st.markdown(
                    '<div class="dpr-finding"'
                    + (
                        ' style="border-left-color: var(--dpr-finding)">'
                        if conflict else '>'
                    )
                    + f"<b>{_escape_html(entry.get('display_name', '?'))}</b>"
                    f'<div class="dpr-finding-body">declares '
                    f"<b>{entry.get('declared_total')}</b></div>"
                    f'<div class="dpr-finding-meta">'
                    f"{_cite_chip(f'p.{entry.get('page')}')}"
                    f"{_cite_chip(entry.get('role') or '?')}</div></div>",
                    unsafe_allow_html=True,
                )
                if conflict:
                    st.warning(
                        f"Internal contradiction: declares "
                        f"{entry['declared_total']} but its own detail rows "
                        f"count {detail_counts[entry['role']]}."
                    )
        for index, (table_id, detail_count) in enumerate(detail_counts.items()):
            with count_columns[len(declared) + index]:
                st.markdown(
                    f'<div class="dpr-finding">'
                    f"<b>Detail rows: {_escape_html(table_id)}</b>"
                    f'<div class="dpr-finding-body">extracted '
                    f"<b>{detail_count}</b> rows</div>"
                    f'<div class="dpr-finding-meta">'
                    f"{_cite_chip('pipeline row count')}</div></div>",
                    unsafe_allow_html=True,
                )

    with st.expander("Rule and comparison record"):
        st.json({
            "rule_id": result["rule_id"],
            "rule_version": result["rule_version"],
            "run_id": result["run_id"],
            "outcome": result["outcome"],
            "match_status": result.get("match_status"),
            "match_basis": selected_finding.get("match_basis"),
            "details": result["details"],
        })

    with st.form(f"review_{selected_finding['finding_id']}"):
        decision_choice = st.selectbox(
            "Reviewer disposition",
            ["CONFIRMED", "DISMISSED", "ESCALATED"],
        )
        reason = st.text_area("Review note (required)", max_chars=500)
        submitted = st.form_submit_button("Save review decision")
    if submitted:
        if not reason.strip():
            st.error("Enter a short reason before saving the decision.")
        else:
            try:
                event_id = record_review_decision(
                    DATABASE_PATH,
                    selected_finding["finding_id"],
                    ReviewStatus(decision_choice),
                    reason,
                )
                st.session_state["review_message"] = (
                    f"Decision saved to review history ({event_id})."
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Decision was not saved: {exc}")

    history = [
        event for event in package.get("review_events", [])
        if event["finding_id"] == selected_finding["finding_id"]
    ]
    if history:
        with st.expander("Review history"):
            st.dataframe(history, width="stretch", hide_index=True)


def _render_package_tab(
    package: dict,
    manifest_by_hash: set[str],
    scope_manifest: dict,
) -> None:
    st.caption(
        "Self-contained, versioned output for review. It is not an NHAI system integration or ingestion contract."
    )
    st.subheader("Files in this run")
    st.dataframe(
        [
            {
                "File": source["file_name"],
                "SHA-256": source["file_hash"],
                "Pages": source["page_count"],
                "Current manifest": "MATCH" if source["file_hash"] in manifest_by_hash else "DIFFERENT VERSION",
            }
            for source in package["source_files"]
        ],
        width="stretch",
        hide_index=True,
    )
    st.subheader("Portable Review Package")
    st.caption(
        f"Schema {package['schema_version']} · run {package['run']['run_id']} · "
        f"{len(package['check_results'])} check results · {len(package['evidence'])} evidence records"
    )
    json_bytes = (json.dumps(package, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    json_column, pdf_column = st.columns(2)
    with json_column:
        st.download_button(
            "Download JSON package",
            data=json_bytes,
            file_name=f"dpr-trace-{package['run']['run_id']}.json",
            mime="application/json",
            width="stretch",
        )
    with pdf_column:
        try:
            pdf_bytes = render_review_pdf(package)
            st.download_button(
                "Download review PDF",
                data=pdf_bytes,
                file_name=f"dpr-trace-{package['run']['run_id']}.pdf",
                mime="application/pdf",
                width="stretch",
            )
        except Exception as exc:
            st.warning(f"PDF export is unavailable: {exc}")

    st.subheader("Demo proof pack")
    st.caption(
        "Submission bundle: the schema-validated package, the canonical "
        "run statistics (single source of truth for every number) and a "
        "human-readable counts sheet — all generated from the ledger."
    )
    stats = run_stats(package, scope_manifest)
    proof = _build_proof_pack(package, stats)
    st.download_button(
        "Export demo proof pack",
        data=proof,
        file_name=f"dpr-trace-proof-{package['run']['run_id']}.zip",
        mime="application/zip",
        width="stretch",
    )


def _build_proof_pack(package: dict, stats: dict) -> bytes:
    """ZIP: package JSON + canonical stats + counts sheet, all from DB."""
    import io  # noqa: PLC0415
    import zipfile  # noqa: PLC0415

    counts_md = "\n".join(
        [
            "# Run counts — generated from the run ledger, not typed",
            "",
            f"- run_id: `{stats['run_id']}`",
            f"- real checks (values compared): {stats['real_checks']}",
            f"- coverage gaps (corpus absent, not checks): {stats['gap_count']}",
            f"- PASS: {stats['pass']}",
            f"- FINDING: {stats['finding']}",
            f"- NOT_ASSESSED (real checks): {stats['not_assessed']}",
            f"- findings: {stats['findings_total']}",
            f"- evidence records: {stats['evidence_records']}",
            f"- structure rows: {stats['structure_rows']}",
            f"- rows in compared segments: {stats['rows_in_compared_segments']}",
            f"- workbook cells: {stats['workbook_cells']}",
            f"- pair / table / workbook results: {stats['pair_results']} / "
            f"{stats['table_results']} / {stats['workbook_results']}",
            "",
            "Coverage gaps:",
            *(
                f"- {g['check_id']} — {g['reason']}"
                for g in stats["coverage_gaps"]
            ),
            "",
            f"profile: {json.dumps(stats['profile'])}",
        ]
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "review_package.json",
            json.dumps(package, indent=2, ensure_ascii=False),
        )
        zf.writestr("run_stats.json", json.dumps(stats, indent=2, default=str))
        zf.writestr("counts.md", counts_md)
    return buffer.getvalue()


def _finding_label(finding: dict, result: dict, evidence_by_id: dict) -> str:
    values = [
        evidence_by_id.get(evidence_id, {}).get("raw_value", "?")
        for evidence_id in result.get("evidence_ids", [])
    ]
    comparison = (
        " vs ".join(values[:2])
        if len(values) == 2
        else "Qty × Rate → Amount"
        if len(values) == 3
        else "No linked evidence"
    )
    return (
        f"{finding['finding_id']} · {comparison} · "
        f"{finding.get('match_status', 'MATCH')} · {finding['review_status']}"
    )


def _result_label(result: dict, evidence_by_id: dict) -> str:
    values = [
        evidence_by_id.get(evidence_id, {}).get("raw_value", "?")
        for evidence_id in result.get("evidence_ids", [])
    ]
    evidence_summary = " ↔ ".join(values[:2]) if values else "No evidence"
    return (
        f"{result['check_id']} · {result['outcome']} · {evidence_summary} · "
        f"{result['summary']}"
    )


def _run_label(run_id: str, recent_runs: list[dict]) -> str:
    run = next(item for item in recent_runs if item["run_id"] == run_id)
    project = run.get("project_reference") or "No project ref"
    return f"{run['timestamp']} · {project} · {run['result_count']} results"


if __name__ == "__main__":
    main()
