"""Print the canonical run statistics as markdown for docs regeneration.

Docs must never carry hand-typed numbers: run this against a persisted
run and paste the output. Usage:

    PYTHONPATH=src python scripts/print_run_stats.py <run_id>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

import yaml  # noqa: E402

from dpr_trace.stats import get_run_stats  # noqa: E402


def main() -> None:
    if len(sys.argv) < 2:
        recent = sorted(
            (REPOSITORY_ROOT / "runs").glob("*/review_package.json"),
            key=lambda p: p.stat().st_mtime,
        )
        if not recent:
            sys.exit("no persisted run package found — pass a run_id")
        run_id = recent[-1].parent.name
    else:
        run_id = sys.argv[1]
    scope = yaml.safe_load(
        (REPOSITORY_ROOT / "config" / "scope_manifest.yaml").read_text()
    )
    stats = get_run_stats(
        run_id,
        REPOSITORY_ROOT / ".dpr_trace" / "dpr_trace.sqlite",
        scope,
    )
    print("| Metric | Value |")
    print("|---|---|")
    keys = [
        "run_id", "evidence_records", "workbook_cells", "structure_rows",
        "structure_evidence_values", "rows_in_compared_segments",
        "real_checks", "gap_count", "pair_results", "table_results",
        "workbook_results", "pass", "finding", "not_assessed",
        "findings_total", "results_total",
    ]
    for key in keys:
        print(f"| {key} | {stats.get(key)} |")
    print("\nCoverage gaps:")
    for gap in stats["coverage_gaps"]:
        print(f"- {gap['check_id']} — {gap['label']}: {gap['reason']}")
    print("\nRaw JSON:")
    print(json.dumps(stats, indent=2, default=str))


if __name__ == "__main__":
    main()
