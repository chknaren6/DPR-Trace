"""Run manifest-scoped validation from local files and export a portable package."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from dpr_trace.configuration import (  # noqa: E402
    load_boq_rule,
    load_validation_configuration,
    load_yaml,
    validate_boq_rule,
)
from dpr_trace.export import render_review_pdf, write_json_package  # noqa: E402
from dpr_trace.extractors.pdf import inspect_pdf  # noqa: E402
from dpr_trace.provenance import source_file_from_bytes  # noqa: E402
from dpr_trace.storage import load_review_package, save_validation_bundle  # noqa: E402
from dpr_trace.validation import run_configured_validation  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run configured DPR checks against local files and write a SQLite run "
            "plus schema-validated JSON/PDF review package."
        )
    )
    parser.add_argument(
        "--input-dir", type=Path, default=REPOSITORY_ROOT / "sample_data/private",
        help="Directory containing exact manifest PDF filenames (default: sample_data/private)",
    )
    parser.add_argument(
        "--boq-file", type=Path,
        help="Optional inventoried XLSX; only the worksheet configured for R-BOQ-01 is checked",
    )
    parser.add_argument(
        "--manifest", type=Path, default=REPOSITORY_ROOT / "data/manifest.json",
    )
    parser.add_argument(
        "--scope", type=Path, default=REPOSITORY_ROOT / "config/scope_manifest.yaml",
    )
    parser.add_argument(
        "--rule-pack", type=Path, default=REPOSITORY_ROOT / "config/rules/r-ch-01.yaml",
    )
    parser.add_argument(
        "--boq-rule", type=Path, default=REPOSITORY_ROOT / "config/rules/r-boq-01.yaml",
    )
    parser.add_argument(
        "--boq-integrity-rule", type=Path,
        default=REPOSITORY_ROOT / "config/rules/r-boq-02.yaml",
    )
    parser.add_argument(
        "--span-rule", type=Path, default=REPOSITORY_ROOT / "config/rules/r-st-01.yaml",
    )
    parser.add_argument(
        "--coverage-rule", type=Path, default=REPOSITORY_ROOT / "config/rules/r-cov-01.yaml",
    )
    parser.add_argument(
        "--presence-rule", type=Path, default=REPOSITORY_ROOT / "config/rules/r-pr-01.yaml",
    )
    parser.add_argument(
        "--count-rule", type=Path, default=REPOSITORY_ROOT / "config/rules/r-cnt-01.yaml",
    )
    parser.add_argument(
        "--spec-rule", type=Path, default=REPOSITORY_ROOT / "config/rules/r-code-01.yaml",
    )
    parser.add_argument(
        "--database", type=Path, default=REPOSITORY_ROOT / ".dpr_trace/dpr_trace.sqlite",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=REPOSITORY_ROOT / "runs",
        help="Parent directory for per-run JSON and PDF packages (excluded from Git)",
    )
    parser.add_argument("--project-reference", help="Optional project reference for this run")
    parser.add_argument(
        "--assurance", action="store_true",
        help="Also write the engagement deliverables: workpaper .xlsx, factual-findings "
             ".pdf, assurance.json and the content seal",
    )
    parser.add_argument(
        "--engagement", type=Path, default=None,
        help="Engagement parameters YAML (default: engagement.yaml next to --scope, if present)",
    )
    return parser


def write_assurance(args: argparse.Namespace, package: dict, scope_manifest: dict, run_dir: Path) -> dict:
    """Engagement deliverables for a fresh run (empty governance ledger)."""
    from dpr_trace.assurance.cockpit import build_assurance
    from dpr_trace.assurance.engagement import load_engagement_config
    from dpr_trace.assurance.report import render_factual_findings_pdf
    from dpr_trace.assurance.workpaper import build_workpaper

    engagement_path = args.engagement or (Path(args.scope).parent / "engagement.yaml")
    config = load_engagement_config(engagement_path)
    view = build_assurance(package, scope_manifest, config, [])
    (run_dir / "workpaper.xlsx").write_bytes(build_workpaper(view, package, []))
    (run_dir / "factual_findings.pdf").write_bytes(render_factual_findings_pdf(view, package))
    (run_dir / "seal.json").write_text(json.dumps(view["seal"], indent=2), encoding="utf-8")
    (run_dir / "assurance.json").write_text(
        json.dumps({k: v for k, v in view.items() if k != "deviation"}, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    return view


def run_from_args(args: argparse.Namespace) -> tuple[str, Path, Path, dict[str, int]]:
    source_manifest, scope_manifest, rule_config = load_validation_configuration(
        args.manifest, args.scope, args.rule_pack
    )
    source_inputs = {}
    for source_record in source_manifest.get("sources", []):
        role = str(source_record["role"])
        source_path = args.input_dir / source_record["file_name"]
        if not source_path.is_file():
            raise ValueError(f"Required source file for role {role!r} is missing: {source_path}")
        content = source_path.read_bytes()
        source_inputs[role] = (inspect_pdf(source_path.name, content), content)

    boq_input = None
    boq_rule = None
    if args.boq_file is not None:
        if not scope_manifest.get("boq_check"):
            raise ValueError("--boq-file was supplied but this scope has no BOQ check configured")
        inventory = {
            item["source_id"]: item for item in source_manifest.get("inventory", [])
        }
        expected = inventory.get(scope_manifest["boq_check"].get("source_inventory_id"))
        if expected is None:
            raise ValueError("Configured BOQ source is missing from the source inventory")
        content = args.boq_file.read_bytes()
        boq_source = source_file_from_bytes(args.boq_file.name, content, page_count=0)
        if boq_source.file_hash != expected["sha256"]:
            raise ValueError("BOQ source hash does not match the inventoried source version")
        if boq_source.file_name != expected["file_name"]:
            raise ValueError("BOQ filename does not match the source inventory")
        boq_rule = load_boq_rule(args.boq_rule)
        validate_boq_rule(boq_rule, scope_manifest)
        boq_input = (boq_source, content)
        boq_integrity_rule = load_yaml(args.boq_integrity_rule)

    if boq_input is None:
        boq_integrity_rule = None
    span_rule = load_yaml(args.span_rule) if any(
        item.get("span_check") for item in scope_manifest.get("comparisons", [])
    ) else None
    coverage_rule = (
        load_yaml(args.coverage_rule) if scope_manifest.get("coverage_check") else None
    )
    presence_rule = load_yaml(args.presence_rule) if any(
        item.get("check_type") == "presence"
        for item in scope_manifest.get("comparisons", [])
    ) else None
    count_rule = (
        load_yaml(args.count_rule) if scope_manifest.get("declared_count_checks") else None
    )
    spec_rule = (
        load_yaml(args.spec_rule) if scope_manifest.get("spec_checks") else None
    )
    bundle = run_configured_validation(
        source_inputs=source_inputs,
        source_manifest=source_manifest,
        scope_manifest=scope_manifest,
        rule_config=rule_config,
        project_reference=args.project_reference,
        boq_input=boq_input,
        boq_rule_config=boq_rule,
        boq_integrity_rule_config=boq_integrity_rule,
        span_rule_config=span_rule,
        coverage_rule_config=coverage_rule,
        presence_rule_config=presence_rule,
        count_rule_config=count_rule,
        spec_rule_config=spec_rule,
    )
    save_validation_bundle(args.database, bundle)
    package = load_review_package(args.database, bundle.run.run_id)
    run_dir = args.output_dir / bundle.run.run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    json_path = run_dir / "review_package.json"
    pdf_path = run_dir / "review_package.pdf"
    write_json_package(package, json_path)
    pdf_path.write_bytes(render_review_pdf(package))
    if getattr(args, "assurance", False):
        args.assurance_view = write_assurance(args, package, scope_manifest, run_dir)

    counts = {name: 0 for name in ("PASS", "FINDING", "NOT_ASSESSED")}
    for result in bundle.results:
        counts[result.outcome.value] += 1
    return bundle.run.run_id, json_path, pdf_path, counts


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        run_id, json_path, pdf_path, counts = run_from_args(args)
    except Exception as exc:
        parser.error(str(exc))
    print(f"Run: {run_id}")
    print("Results: " + " | ".join(f"{name}={count}" for name, count in counts.items()))
    print(f"Portable JSON: {json_path}")
    print(f"Review PDF: {pdf_path}")
    view = getattr(args, "assurance_view", None)
    if view:
        print(f"Assurance: {view['overall_level'].upper()} · {view['headline']}")
        print(f"Content seal: {view['seal']['root']}")
        print(f"Workpaper / report: {json_path.parent / 'workpaper.xlsx'} · {json_path.parent / 'factual_findings.pdf'}")


if __name__ == "__main__":
    main()
