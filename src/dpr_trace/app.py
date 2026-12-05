"""Local Streamlit workbench for the supplied NH-753B sample validation slice."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from dpr_trace.export import render_review_pdf
from dpr_trace.extractors.pdf import inspect_pdf, render_evidence_crop
from dpr_trace.models import Evidence, ReviewStatus
from dpr_trace.storage import (
    list_recent_runs,
    load_review_package,
    record_review_decision,
    save_validation_bundle,
)
from dpr_trace.validation import run_nh753b_sample_validation


DATABASE_PATH = Path(".dpr_trace") / "dpr_trace.sqlite"


def main() -> None:
    st.set_page_config(page_title="DPR Trace", layout="wide")
    st.title("DPR Trace")
    st.caption(
        "Document extraction proposes evidence; deterministic rules check; officers resolve; "
        "every result retains its evidence trail."
    )
    st.info(
        "Local-first prototype for the supplied NH-753B sample. PDF processing stays in this app process. "
        "This adapter covers the Main Report flyover/LVUP tables and Schedule B §§2.9.3/2.9.8 only."
    )

    recent_runs = list_recent_runs(DATABASE_PATH)
    if recent_runs:
        selected_run_id = st.sidebar.selectbox(
            "Recent local runs",
            [run["run_id"] for run in recent_runs],
            format_func=lambda run_id: _run_label(run_id, recent_runs),
        )
        st.session_state["active_run_id"] = selected_run_id

    uploads = st.file_uploader(
        "Upload the sample Main Report and Schedule B PDFs",
        type=["pdf"],
        accept_multiple_files=True,
    )
    if len(uploads) < 2:
        run_id = st.session_state.get("active_run_id")
        if run_id:
            try:
                _render_run(load_review_package(DATABASE_PATH, run_id), {})
            except Exception as exc:
                st.error(f"Could not load the saved run: {exc}")
            return
        st.markdown(
            "#### Validation scope\n"
            "R-CH-01 compares the selected report tables with Schedule B. Chainage is the tested field and is excluded from structure identity."
        )
        return

    upload_contents = [upload.getvalue() for upload in uploads]
    source_records = []
    content_by_source: dict[str, bytes] = {}
    for upload, content in zip(uploads, upload_contents, strict=True):
        try:
            source = inspect_pdf(upload.name, content)
        except Exception as exc:
            st.error(f"Could not read {upload.name}: {exc}")
            return
        source_records.append(source)
        content_by_source[source.source_file_id] = content

    st.subheader("Assign the sample sources")
    col_report, col_schedule = st.columns(2)
    labels = [
        f"{index + 1}. {source.file_name} ({source.page_count} pages)"
        for index, source in enumerate(source_records)
    ]
    with col_report:
        report_index = st.selectbox(
            "Main Report", range(len(source_records)), format_func=lambda index: labels[index]
        )
    with col_schedule:
        schedule_index = st.selectbox(
            "Schedule B", range(len(source_records)), index=1,
            format_func=lambda index: labels[index],
        )

    if report_index == schedule_index:
        st.warning("Choose two different PDFs for the Main Report and Schedule B.")
        return

    report_source = source_records[report_index]
    schedule_source = source_records[schedule_index]
    if report_source.source_file_id == schedule_source.source_file_id:
        st.error("The selected files have the same SHA-256 hash. Choose the distinct Main Report and Schedule B sources.")
        return
    project_reference = st.text_input("Project reference (optional)")

    with st.expander("Scope and rule notes", expanded=False):
        st.markdown(
            """
            - Main Report PDF pages 33–34: Table 6-9 flyovers and Table 6-11 LVUPs.
            - Schedule B PDF pages 12 and 14: §§2.9.3 LVUPs and 2.9.8 flyovers.
            - Flyovers are paired by unique structure type + span arrangement, independent of chainage.
            - LVUPs share the same type and span arrangement. Sequence is only a candidate clue; every pair remains for officer confirmation.
            - A citation/hash/page/bounding-box check gates every comparison. A failed citation becomes NOT_ASSESSED.
            """
        )

    if st.button("Run R-CH-01 validation", type="primary", use_container_width=True):
        try:
            bundle = run_nh753b_sample_validation(
                report_source=report_source,
                report_content=content_by_source[report_source.source_file_id],
                schedule_source=schedule_source,
                schedule_content=content_by_source[schedule_source.source_file_id],
                project_reference=project_reference.strip() or None,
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

    _render_run(package, content_by_source)


def _render_run(package: dict, content_by_source: dict[str, bytes]) -> None:
    run = package["run"]
    results = package["check_results"]
    findings = package["findings"]
    evidence_records = package["evidence"]
    result_by_id = {result["result_id"]: result for result in results}
    finding_by_id = {finding["finding_id"]: finding for finding in findings}
    evidence_by_id = {item["evidence_id"]: item for item in evidence_records}
    source_by_id = {item["source_file_id"]: item for item in package["source_files"]}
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
        )
        for item in evidence_records
    }

    st.divider()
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
    wholly_not_assessed = {
        rule_id for rule_id in {result["check_id"] for result in results}
        if all(
            result["outcome"] == "NOT_ASSESSED"
            for result in results if result["check_id"] == rule_id
        )
    }
    coverage_columns = st.columns(3)
    coverage_columns[0].metric("Chainage comparisons", len(chainage_checked))
    coverage_columns[1].metric("Findings", counts["FINDING"])
    coverage_columns[2].metric("Areas not assessed", len(wholly_not_assessed))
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
        use_container_width=True,
        hide_index=True,
    )

    with st.expander("Source manifest", expanded=False):
        st.dataframe(
            [
                {
                    "File": source["file_name"],
                    "Pages": source["page_count"],
                    "SHA-256": source["file_hash"],
                }
                for source in package["source_files"]
            ],
            use_container_width=True,
            hide_index=True,
        )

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
        use_container_width=True,
        hide_index=True,
    )

    st.subheader("Asset register — extracted source values")
    st.dataframe(
        [
            {
                "Source": source_by_id.get(item["source_file_id"], {}).get("file_name", ""),
                "Page": item["page"],
                "Table / row": item["locator"],
                "Raw chainage": item["raw_value"],
                "Normalized": f"{item['normalized_value']} {item.get('unit') or ''}".strip(),
                "Extraction": item["extraction_method"],
                "Quality": item["extraction_quality"],
                "Quality reason": item["quality_reason"],
            }
            for item in evidence_records
        ],
        use_container_width=True,
        hide_index=True,
    )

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
        evidence_columns = st.columns(2)
        for index, evidence_item in enumerate(linked[:2]):
            source_id = evidence_item["source_file_id"]
            source = source_by_id.get(source_id, {})
            column = evidence_columns[index]
            with column:
                side = "A — Main Report" if index == 0 else "B — Schedule B"
                st.markdown(f"**{side}**")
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
                if content:
                    st.image(
                        render_evidence_crop(content, model_evidence),
                        caption="Source row crop; red outline marks the cited row",
                        use_container_width=True,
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
                "Candidate match: sequence supports the pairing, but the structure identity still needs officer confirmation."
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
                    st.success(f"Decision saved to review history ({event_id}).")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Decision was not saved: {exc}")

        history = [
            event for event in package.get("review_events", [])
            if event["finding_id"] == selected_finding["finding_id"]
        ]
        if history:
            with st.expander("Review history"):
                st.dataframe(history, use_container_width=True, hide_index=True)
    else:
        st.success("No chainage conflicts were flagged in this run. The PASS comparisons remain available above.")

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
            use_container_width=True,
        )
    with pdf_col:
        try:
            pdf_bytes = render_review_pdf(package)
            st.download_button(
                "Download review PDF",
                data=pdf_bytes,
                file_name=f"dpr-trace-{run['run_id']}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        except Exception as exc:
            st.warning(f"PDF export is unavailable: {exc}")


def _finding_label(finding: dict, result: dict, evidence_by_id: dict) -> str:
    values = [
        evidence_by_id.get(evidence_id, {}).get("raw_value", "?")
        for evidence_id in result.get("evidence_ids", [])
    ]
    comparison = " vs ".join(values[:2])
    return (
        f"{finding['finding_id']} · {comparison} · "
        f"{finding.get('match_status', 'MATCH')} · {finding['review_status']}"
    )


def _run_label(run_id: str, recent_runs: list[dict]) -> str:
    run = next(item for item in recent_runs if item["run_id"] == run_id)
    project = run.get("project_reference") or "No project ref"
    return f"{run['timestamp']} · {project} · {run['result_count']} results"


if __name__ == "__main__":
    main()
