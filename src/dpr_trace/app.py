"""Local Streamlit workbench for manifest-scoped DPR validation."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from dpr_trace.configuration import (
    load_boq_rule,
    load_validation_configuration,
    validate_boq_rule,
)
from dpr_trace.adapters.pdf_tables import discover_candidate_pages
from dpr_trace.export import render_review_pdf
from dpr_trace.extractors.pdf import inspect_pdf, render_evidence_crop
from dpr_trace.models import Evidence, ReviewStatus, SourceFile
from dpr_trace.provenance import source_file_from_bytes
from dpr_trace.storage import (
    list_recent_runs,
    load_review_package,
    record_review_decision,
    save_validation_bundle,
    search_evidence,
)
from dpr_trace.validation import run_configured_validation


DATABASE_PATH = Path(".dpr_trace") / "dpr_trace.sqlite"
SOURCE_MANIFEST_PATH = Path("data/manifest.json")
SCOPE_MANIFEST_PATH = Path("config/scope_manifest.yaml")
RULE_PACK_PATH = Path("config/rules/r-ch-01.yaml")
BOQ_RULE_PACK_PATH = Path("config/rules/r-boq-01.yaml")


def main() -> None:
    st.set_page_config(page_title="DPR Trace", layout="wide")
    st.title("DPR Trace")
    st.caption(
        "Document extraction proposes evidence; deterministic rules check; officers resolve; "
        "every result retains its evidence trail."
    )
    st.info(
        "Local-first prototype. Scope, source versions, page segments and matching fields are loaded from configuration. "
        "PDF processing stays in this app process."
    )

    try:
        source_manifest, scope_manifest, rule_config = load_validation_configuration(
            SOURCE_MANIFEST_PATH, SCOPE_MANIFEST_PATH, RULE_PACK_PATH
        )
        boq_rule_config = None
        if scope_manifest.get("boq_check"):
            boq_rule_config = load_boq_rule(BOQ_RULE_PACK_PATH)
            validate_boq_rule(boq_rule_config, scope_manifest)
    except Exception as exc:
        st.error(f"Validation configuration could not be loaded: {exc}")
        return

    recent_runs = list_recent_runs(DATABASE_PATH)
    if recent_runs:
        selected_run_id = st.sidebar.selectbox(
            "Recent local runs",
            [run["run_id"] for run in recent_runs],
            format_func=lambda run_id: _run_label(run_id, recent_runs),
        )
        st.session_state["active_run_id"] = selected_run_id

    uploads = st.file_uploader(
        "Upload the PDFs configured in the source manifest",
        type=["pdf"],
        accept_multiple_files=True,
    )
    boq_upload = st.file_uploader(
        "Optional BOQ workbook (only the configured worksheet is checked)",
        type=["xlsx"],
        accept_multiple_files=False,
        key="boq_upload",
    )
    required_roles = list(scope_manifest["source_ids_by_role"])
    if len(uploads) < len(required_roles):
        run_id = st.session_state.get("active_run_id")
        if run_id:
            try:
                _render_run(
                    load_review_package(DATABASE_PATH, run_id), {}, source_manifest
                )
            except Exception as exc:
                st.error(f"Could not load the saved run: {exc}")
            return
        st.markdown(
            "#### Validation scope\n"
            f"Upload {len(required_roles)} configured source file(s) to enable validation. "
            f"The current rule tests `{rule_config['tested_field']}` and uses identity fields "
            f"{', '.join(rule_config['identity_fields'])}."
        )
        return

    expected_by_hash = {
        item["sha256"]: item for item in source_manifest.get("sources", [])
    }
    source_inputs: dict[str, tuple[SourceFile, bytes]] = {}
    content_by_source: dict[str, bytes] = {}
    rejected_files = []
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
            continue
        role = str(expected["role"])
        if role not in required_roles or role in source_inputs:
            rejected_files.append(upload.name)
            continue
        source_inputs[role] = (source, content)
        content_by_source[source.source_file_id] = content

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
        manifest_rows.append({
            "Role": role,
            "Configured file": expected["file_name"],
            "Expected SHA-256": expected["sha256"],
            "Live SHA-256": actual.file_hash if actual else "Not uploaded",
            "Hash verified": actual is not None and actual.file_hash == expected["sha256"],
            "Pages": actual.page_count if actual else expected["page_count"],
        })
    if scope_manifest.get("boq_check"):
        expected_boq = next((
            item for item in source_manifest.get("inventory", [])
            if item.get("source_id") == scope_manifest["boq_check"].get("source_inventory_id")
        ), None)
        if expected_boq:
            live_boq_hash = (
                boq_input[0].file_hash if boq_input else "Not uploaded (optional check)"
            )
            manifest_rows.append({
                "Role": "optional BOQ worksheet",
                "Configured file": expected_boq["file_name"],
                "Expected SHA-256": expected_boq["sha256"],
                "Live SHA-256": live_boq_hash,
                "Hash verified": bool(boq_input and live_boq_hash == expected_boq["sha256"]),
                "Pages": 0,
            })
    st.subheader("Live source manifest verification")
    st.dataframe(manifest_rows, width="stretch", hide_index=True)
    if rejected_files:
        st.warning(
            "Ignored file(s) not uniquely matched to the manifest: "
            + ", ".join(rejected_files)
        )

    missing_roles = [role for role in required_roles if role not in source_inputs]
    if missing_roles:
        st.error(
            "Run blocked: required source file hash is missing or does not match the manifest for role(s): "
            + ", ".join(missing_roles)
        )
        run_id = st.session_state.get("active_run_id")
        if run_id:
            _render_run(load_review_package(DATABASE_PATH, run_id), {}, source_manifest)
        return

    project_reference = st.text_input(
        "Project reference (optional)",
        value=str(scope_manifest.get("project_reference") or ""),
    )
    with st.expander("Configured tables and rule", expanded=False):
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

    _render_run(package, content_by_source, source_manifest)


def _render_run(
    package: dict,
    content_by_source: dict[str, bytes],
    source_manifest: dict,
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
        item["sha256"]: item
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
    review_message = st.session_state.get("review_message")
    if review_message:
        st.success(review_message)
    st.subheader("Run coverage")
    st.caption(
        f"{run['run_id']} · {run['timestamp']} · {run['rule_pack_version']} · "
        f"{run['severity_policy_version']} · {len(package['source_files'])} source files · "
        "Machine-generated for officer review"
    )
    counts = {name: 0 for name in ("PASS", "FINDING", "NOT_ASSESSED")}
    for result in results:
        counts[result["outcome"]] = counts.get(result["outcome"], 0) + 1
    chainage_checked = [
        result for result in results
        if result["check_id"] == "R-CH-01" and result["outcome"] in {"PASS", "FINDING"}
    ]
    coverage_columns = st.columns(4)
    coverage_columns[0].metric("Chainage comparisons", len(chainage_checked))
    boq_checked = [
        result for result in results
        if result["check_id"] == "R-BOQ-01" and result["outcome"] in {"PASS", "FINDING"}
    ]
    coverage_columns[1].metric("BOQ rows assessed", len(boq_checked))
    coverage_columns[2].metric("Findings", counts["FINDING"])
    coverage_columns[3].metric("Not assessed results", counts["NOT_ASSESSED"])
    coverage_by_rule: dict[str, list[dict]] = {}
    for result in results:
        coverage_by_rule.setdefault(result["check_id"], []).append(result)
    st.dataframe(
        [
            {
                "Check": rule_id,
                "Pass": sum(item["outcome"] == "PASS" for item in group),
                "Finding": sum(item["outcome"] == "FINDING" for item in group),
                "Not assessed": sum(item["outcome"] == "NOT_ASSESSED" for item in group),
                "Reason / verdict": "; ".join(sorted({
                    item.get("not_assessed_reason") or item.get("verdict_status")
                    for item in group
                    if item.get("not_assessed_reason") or item.get("verdict_status")
                })) or "—",
            }
            for rule_id, group in sorted(coverage_by_rule.items())
        ],
        width="stretch",
        hide_index=True,
    )

    with st.expander("Source manifest", expanded=False):
        st.dataframe(
            [
                {
                    "File": source["file_name"],
                    "Pages": source["page_count"],
                    "Recorded SHA-256": source["file_hash"],
                    "Current manifest": (
                        "MATCH" if source["file_hash"] in manifest_by_hash else "DIFFERENT VERSION"
                    ),
                }
                for source in package["source_files"]
            ],
            width="stretch",
            hide_index=True,
        )
        inventory = source_manifest.get("inventory", [])
        if inventory:
            st.caption("Reference files are inventoried; a workbook enters a run only when selected and hash-verified.")
            st.dataframe(
                [
                    {
                        "Reference file": item["file_name"],
                        "Type": item["file_type"],
                        "SHA-256": item["sha256"],
                        "Worksheets recorded": len(item.get("sheet_names", [])),
                        "Available for optional validation": item.get(
                            "available_for_optional_validation", False
                        ),
                        "In default run": item.get("included_in_default_run", False),
                    }
                    for item in inventory
                ],
                width="stretch",
                hide_index=True,
            )
            with st.expander("Recorded worksheet names", expanded=False):
                for item in inventory:
                    st.markdown(f"**{item['file_name']}**")
                    st.write(", ".join(item.get("sheet_names", [])))

    st.subheader("Check results")
    st.dataframe(
        [
            {
                "Rule": f"{result['rule_id']} v{result['rule_version']}",
                "Result": result["outcome"],
                "Match": result.get("match_status") or "—",
                "Verdict": result.get("verdict_status") or "—",
                "Not assessed reason": result.get("not_assessed_reason") or "—",
                "Summary": result["summary"],
                "Evidence": len(result.get("evidence_ids", [])),
            }
            for result in results
        ],
        width="stretch",
        hide_index=True,
    )

    st.subheader("Inspect any check result")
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
    st.json(selected_result["details"])
    result_evidence = [
        evidence_by_id[evidence_id]
        for evidence_id in selected_result.get("evidence_ids", [])
        if evidence_id in evidence_by_id
    ]
    if result_evidence:
        result_columns = st.columns(max(1, min(len(result_evidence), 3)))
        for index, evidence_item in enumerate(result_evidence[:3]):
            source_id = evidence_item["source_file_id"]
            source = source_by_id.get(source_id, {})
            with result_columns[index]:
                if len(result_evidence) == 2:
                    evidence_label = f"Evidence {('A', 'B')[index]}"
                else:
                    evidence_label = f"Evidence {index + 1}"
                st.markdown(f"**{evidence_label}**")
                if evidence_item.get("worksheet_name"):
                    st.write(
                        f"{source.get('file_name', source_id)} · "
                        f"{evidence_item['worksheet_name']}!{evidence_item['cell_ref']}"
                    )
                else:
                    st.write(
                        f"{source.get('file_name', source_id)} · PDF page {evidence_item['page']} · "
                        f"{evidence_item['locator']}"
                    )
                st.write(
                    f"Raw: `{evidence_item['raw_value']}` → "
                    f"Normalized: `{evidence_item['normalized_value']} {evidence_item.get('unit') or ''}`"
                )
                st.caption(
                    f"{evidence_item['extraction_quality']} · {evidence_item['extraction_method']} · "
                    f"{evidence_item['quality_reason']}"
                )
                if evidence_item.get("snippet_text"):
                    st.code(evidence_item["snippet_text"], language=None)
                content = content_by_source.get(source_id)
                if content and not evidence_item.get("worksheet_name"):
                    st.image(
                        render_evidence_crop(
                            content, evidence_models[evidence_item["evidence_id"]]
                        ),
                        caption="Source row crop; red outline marks the cited value cell",
                        width="stretch",
                    )
                elif not evidence_item.get("worksheet_name"):
                    st.warning("Re-upload this source file to preview its evidence crop.")
                elif evidence_item.get("formula_text"):
                    st.caption(f"Source formula: {evidence_item['formula_text']}")
    elif selected_result.get("not_assessed_reason"):
        st.info(
            f"No evidence was available for this result. Reason: "
            f"{selected_result['not_assessed_reason']}"
        )

    st.subheader("Asset register — extracted source values")
    st.dataframe(
        [
            {
                "Source": source_by_id.get(item["source_file_id"], {}).get("file_name", ""),
                "Page / sheet": (
                    f"{item['worksheet_name']}!{item['cell_ref']}"
                    if item.get("worksheet_name")
                    else str(item["page"])
                ),
                "Source locator": item["locator"],
                "Table ID": item.get("table_id"),
                "Row ID": item.get("row_id"),
                "Raw value": item["raw_value"],
                "Normalized": f"{item['normalized_value']} {item.get('unit') or ''}".strip(),
                "Extraction": item["extraction_method"],
                "Quality": item["extraction_quality"],
                "Quality reason": item["quality_reason"],
            }
            for item in evidence_records
        ],
        width="stretch",
        hide_index=True,
    )
    search_query = st.text_input(
        "Search this run's extracted evidence",
        placeholder="Chainage, structure wording, or source locator",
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

    st.subheader(f"Findings requiring officer review ({len(findings)})")
    if findings:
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
        linked = [
            evidence_by_id[evidence_id]
            for evidence_id in result.get("evidence_ids", [])
            if evidence_id in evidence_by_id
        ]
        evidence_columns = st.columns(max(1, min(len(linked), 3)))
        for index, evidence_item in enumerate(linked[:3]):
            source_id = evidence_item["source_file_id"]
            source = source_by_id.get(source_id, {})
            column = evidence_columns[index]
            with column:
                side = (
                    f"Evidence {('A', 'B')[index]}"
                    if len(linked) == 2 and index < 2
                    else f"Evidence cell {index + 1}"
                )
                st.markdown(f"**{side}**")
                if evidence_item.get("worksheet_name"):
                    st.write(
                        f"{source.get('file_name', source_id)} · "
                        f"worksheet {evidence_item['worksheet_name']} · cell {evidence_item['cell_ref']}"
                    )
                else:
                    st.write(
                        f"{source.get('file_name', source_id)} · PDF page {evidence_item['page']} · "
                        f"{evidence_item['locator']}"
                    )
                st.write(
                    f"Raw: `{evidence_item['raw_value']}` → "
                    f"Normalized: `{evidence_item['normalized_value']} {evidence_item.get('unit') or ''}`"
                )
                st.caption(
                    f"Extraction: {evidence_item['extraction_quality']} — "
                    f"{evidence_item['quality_reason']}"
                )
                if evidence_item.get("snippet_text"):
                    st.code(evidence_item["snippet_text"], language=None)
                content = content_by_source.get(source_id)
                model_evidence = evidence_models[evidence_item["evidence_id"]]
                if content and not evidence_item.get("worksheet_name"):
                    st.image(
                        render_evidence_crop(content, model_evidence),
                        caption="Source row crop; red outline marks the exact chainage cell",
                        width="stretch",
                    )
                elif evidence_item.get("worksheet_name"):
                    st.caption(
                        f"Workbook cell evidence · formula: "
                        f"{evidence_item.get('formula_text') or 'constant value'}"
                    )
                else:
                    st.warning("Re-upload this source file to preview its evidence crop.")

        st.markdown("**Check details**")
        st.json(result["details"])
        st.markdown(
            f"**Impact:** {selected_finding['impact_type']}  \n"
            f"**Severity:** {selected_finding['severity']}  \n"
            f"**Review state:** {selected_finding['review_status']}  \n"
            f"**Suggested action:** {selected_finding['suggested_action']}"
        )
        if selected_finding.get("match_status") == "CANDIDATE_MATCH":
            st.warning(
                "Candidate match: the configured identity fields were not unique. "
                "Review the recorded supporting clues and confirm identity before resolution."
            )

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
    else:
        st.success("No findings were generated in this run. Assessed PASS results remain available above.")

    st.subheader("Portable Review Package")
    st.caption(
        "Self-contained, versioned output for review. It is not an NHAI system integration or ingestion contract."
    )
    json_bytes = (json.dumps(package, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    json_col, pdf_col = st.columns(2)
    with json_col:
        st.download_button(
            "Download JSON package",
            data=json_bytes,
            file_name=f"dpr-trace-{run['run_id']}.json",
            mime="application/json",
            width="stretch",
        )
    with pdf_col:
        try:
            pdf_bytes = render_review_pdf(package)
            st.download_button(
                "Download review PDF",
                data=pdf_bytes,
                file_name=f"dpr-trace-{run['run_id']}.pdf",
                mime="application/pdf",
                width="stretch",
            )
        except Exception as exc:
            st.warning(f"PDF export is unavailable: {exc}")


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
