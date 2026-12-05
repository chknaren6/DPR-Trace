"""Streamlit skeleton for local source inspection and evidence review."""

import streamlit as st

from dpr_trace.extractors.pdf import (
    extract_page_spans,
    extract_table_candidates,
    inspect_pdf,
    render_page,
)


def main() -> None:
    st.set_page_config(page_title="DPR Trace", layout="wide")
    st.title("DPR Trace")
    st.caption("AI may assist extraction; deterministic rules check; officers resolve; every result retains its evidence trail.")
    st.info(
        "Prototype skeleton: upload selected PDFs to inspect provenance, page text and source coordinates. "
        "The NH-753B chainage table adapter is the next build stage."
    )

    uploads = st.file_uploader(
        "Select report and technical schedule PDFs",
        type=["pdf"],
        accept_multiple_files=True,
    )
    if not uploads:
        st.markdown("### Planned first check: R-CH-01 chainage consistency")
        st.write("Scope: one report table and one schedule table, with chainage excluded from structure identity.")
        return

    inspected = []
    contents: dict[str, bytes] = {}
    for upload in uploads:
        content = upload.getvalue()
        try:
            source = inspect_pdf(upload.name, content)
        except Exception as exc:
            st.error(f"Could not read {upload.name}: {exc}")
            continue
        inspected.append(source)
        contents[source.source_file_id] = content

    if not inspected:
        return

    st.subheader("Source manifest")
    st.dataframe(
        [
            {
                "file": source.file_name,
                "SHA-256": source.file_hash,
                "pages": source.page_count,
                "source_file_id": source.source_file_id,
            }
            for source in inspected
        ],
        use_container_width=True,
        hide_index=True,
    )

    selected = st.selectbox("Inspect source", inspected, format_func=lambda item: item.file_name)
    page_number = st.number_input(
        "Page number",
        min_value=1,
        max_value=max(1, selected.page_count),
        value=1,
        step=1,
    )
    left, right = st.columns([1.2, 1])
    with left:
        st.image(
            render_page(contents[selected.source_file_id], int(page_number)),
            caption=f"{selected.file_name} — PDF page {page_number}",
        )
    with right:
        spans = extract_page_spans(selected, contents[selected.source_file_id], int(page_number))
        st.caption(f"Extracted {len(spans)} text spans; coordinates are in PDF points.")
        st.dataframe(
            [
                {
                    "text": span.raw_value,
                    "locator": span.locator,
                    "bbox": span.bbox,
                    "quality": span.extraction_quality.value,
                }
                for span in spans
            ],
            use_container_width=True,
            hide_index=True,
        )
        tables = extract_table_candidates(contents[selected.source_file_id], int(page_number))
        with st.expander(f"Table candidates ({len(tables)})"):
            for table in tables:
                st.caption(f"Table candidate {table['table_index']} — bbox {table['bbox']}")
                st.dataframe(table["rows"], use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
