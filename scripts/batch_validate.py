"""Run configured validation over many projects and emit a portfolio summary.

Each subdirectory of --projects-root (or each directory listed via
--project-dir) is treated as one project: it must contain data/manifest.json,
config/scope_manifest.yaml and the rule packs used by validate_run.py. Every
project gets its own SQLite file and run directory; the batch prints one
status line per project and writes portfolio_summary.json so a reviewer can
compare runs across many DPRs.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import traceback

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts"))

from validate_run import build_parser, run_from_args  # noqa: E402


def build_batch_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run configured validation across a folder of DPR projects."
    )
    parser.add_argument(
        "--projects-root", type=Path,
        help="Parent folder; each child containing data/manifest.json is validated",
    )
    parser.add_argument(
        "--project-dir", type=Path, action="append", default=[],
        help="Explicit project directory (repeatable)",
    )
    parser.add_argument(
        "--summary", type=Path,
        help="Where to write portfolio_summary.json (default: <projects-root>/portfolio_summary.json)",
    )
    return parser


def project_dirs(args: argparse.Namespace) -> list[Path]:
    dirs = list(args.project_dir)
    if args.projects_root:
        dirs.extend(
            child for child in sorted(args.projects_root.iterdir())
            if child.is_dir() and (child / "data" / "manifest.json").is_file()
        )
    return dirs


def run_project(project: Path) -> dict:
    parser = build_parser()
    input_dir = project / "input"
    if not input_dir.is_dir():
        input_dir = project / "sample_data" / "private"
    rule_dir = project / "config" / "rules"
    argv = [
        "--input-dir", str(input_dir),
        "--manifest", str(project / "data" / "manifest.json"),
        "--scope", str(project / "config" / "scope_manifest.yaml"),
        "--rule-pack", str(rule_dir / "r-ch-01.yaml"),
        "--database", str(project / ".dpr_trace" / "dpr_trace.sqlite"),
        "--output-dir", str(project / "runs"),
    ]
    for flag, name in (
        ("--boq-rule", "r-boq-01.yaml"),
        ("--boq-integrity-rule", "r-boq-02.yaml"),
        ("--span-rule", "r-st-01.yaml"),
        ("--coverage-rule", "r-cov-01.yaml"),
        ("--presence-rule", "r-pr-01.yaml"),
        ("--count-rule", "r-cnt-01.yaml"),
    ):
        candidate = rule_dir / name
        if candidate.is_file():
            argv += [flag, str(candidate)]
    boq_files = sorted(input_dir.glob("*.xlsx"))
    if boq_files:
        argv += ["--boq-file", str(boq_files[0])]
    args = parser.parse_args(argv)
    run_id, json_path, pdf_path, counts = run_from_args(args)
    return {
        "project": project.resolve().name,
        "run_id": run_id,
        "counts": counts,
        "package": str(json_path),
    }


def main() -> None:
    parser = build_batch_parser()
    args = parser.parse_args()
    projects = project_dirs(args)
    if not projects:
        parser.error("No project directories found (need data/manifest.json)")
    summary = []
    for project in projects:
        try:
            entry = run_project(project)
            counts = entry["counts"]
            print(
                f"{project.name}: PASS={counts['PASS']} "
                f"FINDING={counts['FINDING']} NOT_ASSESSED={counts['NOT_ASSESSED']}"
            )
            summary.append(entry)
        except Exception as exc:
            print(f"{project.name}: FAILED — {exc}")
            summary.append({"project": project.name, "error": str(exc),
                            "traceback": traceback.format_exc(limit=3)})
    summary_path = args.summary or (args.projects_root / "portfolio_summary.json" if args.projects_root else Path("portfolio_summary.json"))
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Portfolio summary: {summary_path}")


if __name__ == "__main__":
    main()
