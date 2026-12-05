"""Propose table segments for a new PDF so onboarding is minutes, not hand-written YAML.

Scans each page's text layer for lines that look like structure-table headers
(lines mentioning Chainage/Ch. plus a structure keyword) and prints a draft
``tables`` list for config/scope_manifest.yaml. An officer reviews and edits the
proposal — the tool never changes validation scope by itself.
"""

from __future__ import annotations

import argparse
import re

import pymupdf

TABLE_CAPTION = re.compile(r"\btable\s+\d+[-.]\d+\b", re.IGNORECASE)
SECTION_NUMBER = re.compile(r"^\s*\d+(?:\.\d+){1,3}\s+\S")
DETAILS_OF = re.compile(r"\b(details|summary|list|locations?)\s+of\b", re.IGNORECASE)
STRUCTURE_KEYWORDS = (
    "vup", "svup", "lvup", "pup", "vop", "flyover", "bridge",
    "culvert", "intersection", "u-turn", "uturn", "fob", "underpass",
    "overpass", "slip", "truck", "bus", " rob", "ramp", "structure",
    "chainage", "underpasses",
)


def looks_like_table_header(line: str) -> bool:
    if len(line) > 120:
        return False
    low = line.lower()
    if TABLE_CAPTION.search(line):
        return True
    if SECTION_NUMBER.match(line) and any(k in low for k in STRUCTURE_KEYWORDS):
        return True
    if DETAILS_OF.search(line) and any(k in low for k in STRUCTURE_KEYWORDS):
        return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Propose scope-manifest table segments from a PDF's text layer."
    )
    parser.add_argument("pdf", help="PDF to scan")
    parser.add_argument("--context", type=int, default=2,
                        help="Lines of context to show around each hit")
    args = parser.parse_args()

    doc = pymupdf.open(args.pdf)
    hits = []
    for index in range(doc.page_count):
        page = doc[index]
        lines = [ln.strip() for ln in page.get_text("text").splitlines() if ln.strip()]
        for i, line in enumerate(lines):
            if looks_like_table_header(line):
                context = lines[max(0, i - args.context): i + 1]
                hits.append((index + 1, i, context))

    if not hits:
        print("No table-header-like lines found. Check for a text layer "
              "(scanned pages need OCR first).")
        return

    print(f"# {len(hits)} candidate table headers in {args.pdf}")
    print("# Review each hit, keep real tables, then copy into scope_manifest.yaml")
    print("tables:")
    for page_no, line_idx, context in hits:
        anchor = context[-1]
        print(f"  # page {page_no}, line {line_idx}: context {context!r}")
        print(
            "  - table_id: TODO_%s_p%s\n"
            "    display_name: \"TODO\"\n"
            "    source_role: TODO_role\n"
            "    page_segments:\n"
            "      - page: %s\n"
            "        start_anchor: %r\n"
            "        stop_anchor: null\n"
            % (re.sub(r"[^a-z0-9]+", "_", anchor.lower())[:24], page_no,
               page_no, anchor)
        )


if __name__ == "__main__":
    main()
