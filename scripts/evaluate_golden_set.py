"""Compare a Portable Review Package to a private, hand-checked golden set."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def evaluate(package: dict[str, Any], golden: dict[str, Any], manifest: dict[str, Any]) -> tuple[int, int, int]:
    source_id_by_hash = {
        source["sha256"]: source["source_id"]
        for source in manifest.get("sources", [])
    }
    evidence_by_key = {}
    for evidence in package.get("evidence", []):
        source = next(
            (item for item in package.get("source_files", [])
             if item["source_file_id"] == evidence["source_file_id"]),
            None,
        )
        if source is None:
            continue
        source_id = source_id_by_hash.get(source["file_hash"])
        if source_id is None:
            continue
        key = (source_id, evidence.get("table_id"), str(evidence.get("row_id")))
        evidence_by_key[key] = evidence

    total = len(golden.get("fields", []))
    extracted_correct = 0
    location_correct = 0
    for expected in golden.get("fields", []):
        key = (
            expected["source_id"],
            expected["table_id"],
            str(expected["row_id"]),
        )
        actual = evidence_by_key.get(key)
        if actual is None:
            continue
        if str(actual.get("raw_value")) == str(expected["raw_value"]):
            extracted_correct += 1
        if (
            int(actual.get("page", -1)) == int(expected["page"])
            and actual.get("table_id") == expected["table_id"]
            and str(actual.get("row_id")) == str(expected["row_id"])
            and actual.get("locator") == expected["locator"]
        ):
            location_correct += 1
    return extracted_correct, location_correct, total


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate extraction against a local-only hand-checked golden set."
    )
    parser.add_argument("review_package", type=Path)
    parser.add_argument("--golden", type=Path, default=Path("tests/golden_set.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    args = parser.parse_args()
    if not args.golden.exists():
        parser.error(
            f"Private golden set not found at {args.golden}; it is excluded from Git by design."
        )
    package = json.loads(args.review_package.read_text(encoding="utf-8"))
    golden = json.loads(args.golden.read_text(encoding="utf-8"))
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    fields, locations, total = evaluate(package, golden, manifest)
    print(f"Hand-checked chainage extraction: {fields}/{total}")
    print(f"Page/table/row locator accuracy: {locations}/{total}")


if __name__ == "__main__":
    main()
