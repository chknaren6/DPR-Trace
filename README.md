# DPR Trace

An evidence-linked validation module for selected DPR technical schedules. The prototype is built around one rule: **every result must be reproducible from cited source evidence and a versioned rule.** It supports review; it does not decide which conflicting source governs.

## What works in this prototype

- Manifest-scoped PDF ingestion with SHA-256 and page-count verification. A changed source file is rejected until a new source version and scope are configured.
- Coordinate-aware chainage extraction from configured, anchored table segments. Evidence retains the raw value, normalized metres, page, table/row, exact value bounding box, row context crop, extraction method and quality reason.
- Rule-specific structure matching from `config/rules/r-ch-01.yaml`. Chainage is explicitly excluded from identity. Available identity fields are evaluated per pair; repeated LVUP identities remain candidate matches, and ambiguous rows are not silently paired as confirmed.
- Deterministic R-CH-01 comparison with citation and two-source cardinality gates. A broken source hash, page, value citation or bounding box blocks assessment.
- Optional R-BOQ-01 arithmetic for one explicitly configured, hash-verified workbook worksheet. Each assessed row requires three cell citations (quantity, rate, amount); calculation uses `Decimal` and the amount cell's displayed precision. The workbook does not enter the default PDF-only run.
- Coverage results for checks that were not run, a conservative prototype severity policy, officer review events, an optional FTS5 evidence search, and portable JSON/PDF review exports.
- Optional page discovery that suggests likely table pages from text-layer signals. It never changes the configured scope automatically.

No LLM, embeddings or autonomous agents are in the sample validation path. Structured extraction feeds bounded Python components: Adapter → Matcher → Checker → Presenter. Semantic retrieval may be explored offline later; it cannot confirm identity or determine a check result.

## Current scope

R-CH-01 cross-document chainage checking is the primary cross-document rule. R-BOQ-01 is an optional arithmetic check limited to the single configured abstract worksheet; it does not validate workbook subtotals, the full estimate, duplicate items or quantities across documents. Sample scope and source inventory are configuration-driven in `config/`, `data/manifest.json` and `config/rules/`.

The inventoried cost-estimate workbook is optional. When selected, the app verifies its exact hash and filename, loads only the configured worksheet, and records worksheet/cell references plus formula metadata. In the supplied sample, 17 rows were assessed and reconciled at the amount cells' displayed precision. This is a result count for that configured sheet, not an extraction-accuracy claim. Without the workbook, BOQ remains `NOT_ASSESSED`. Completeness and code compliance remain `NOT_ASSESSED` unless a source-defined checklist or exact clause text/version is configured. The code-compliance verdict remains abstained when its reference is absent.

A local, hand-checked control set is used to measure the configured BOQ worksheet separately from the arithmetic result. The latest run scored 51/51 cells for extracted values, 51/51 worksheet/cell/row locators, 17/17 amount formula references and 17/17 recalculated amounts. These denominators apply only to the listed cells and rows in that one worksheet; they are not whole-DPR accuracy claims. The BOQ control set is sample-derived, excluded from Git, and must remain local under the Hackathon material-use restriction.

Severity is not inferred from chainage distance. Candidate-match conflicts remain pending officer assessment. The policy at `config/rules/severity_policy_prototype_v1.0.md` is prototype-owned and is not NHAI-approved.

## Validation records and exports

SQLite stores source files, evidence, check runs, results, findings and review events. Review events are append-only; a later event can refer to the event it supersedes. A reviewer decision and its event are written atomically. FTS5 is only a workbench search aid; the same search falls back to SQLite `LIKE` if FTS5 is unavailable.

The Portable Review Package is validated against `schemas/review_package_v1.json` before JSON or PDF export. It is a self-contained review artifact, not an NHAI ingestion contract or a live integration.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
python scripts/prepare_sample.py "/path/to/downloaded-sample.zip" --include-inventory
python scripts/validate_run.py --input-dir sample_data/private
streamlit run src/dpr_trace/app.py
```

`prepare_sample.py` extracts only hash-listed PDFs by default. `--include-inventory` also extracts files explicitly marked available for optional validation, including the inventoried workbook. `validate_run.py` runs the manifest-scoped checks without the UI and writes a SQLite run plus schema-validated JSON/PDF under ignored `runs/<run_id>/`. Add the exact inventoried workbook to enable R-BOQ-01:

```bash
python scripts/validate_run.py \
  --input-dir sample_data/private \
  --boq-file "sample_data/private/Cost Estimate - Road works (R4) (15.09.2026).xlsx"
```

The Streamlit app verifies hashes before a run too. The `sample_data/private/` directory, local database, generated review packages and private sample golden set are excluded from Git.

## Synthetic demo and UI smoke test

Generate a public-safe demo project containing two one-page synthetic PDFs, a small workbook, and matching source/rule configuration:

```bash
python scripts/generate_synthetic_demo.py
cd synthetic_demo
streamlit run ../src/dpr_trace/app.py
```

The app labels this project as synthetic and accepts only exact manifest-hash matches. The upload audit shows the uploaded filename, hash prefix, detected role and verification status; rejected files cannot be mixed into a run or leave a stale run visible as if it used those files. The Overview adds a result-count chart by check, while Explore evidence adds a chainage profile and filters for source and extraction quality. Neither visualization establishes identity or decides pass/fail.

The generated project demonstrates a confirmed chainage `PASS`, two sequence-based candidate matches (one with a chainage conflict), a BOQ arithmetic `PASS` and `FINDING`, plus two `NOT_ASSESSED` coverage checks. These are generated workflow examples, not NHAI findings. `synthetic_demo/` is excluded from Git.

The generator, CLI, UI review decision and export flow are exercised together by a synthetic-only integration test:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p 'test_synthetic_demo.py' -v
```

## Local Docker run

```bash
docker compose up --build
```

Open `http://127.0.0.1:8501`. The app is bound to loopback for local demonstration. SQLite state persists in the configured Docker volume; source PDFs are processed from the upload request and are not copied into the database. This is a local prototype deployment, not a production NHAI service.

## Verification

The committed suite uses synthetic PDFs and generated workbooks only:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

For local sample evaluation, hand-check the extracted fields into `tests/golden_set.json` and compare an exported JSON package:

```bash
python scripts/evaluate_golden_set.py /path/to/review-package.json
```

That sample-derived golden file is intentionally ignored by Git under the Hackathon sample-use restriction. The evaluator prints extraction and page/table/row reference counts with denominators; it does not turn those results into general accuracy claims.

The optional BOQ control evaluator is likewise local-only:

```bash
python scripts/evaluate_boq_golden_set.py /path/to/review-package.json
```

It checks displayed cell values, cell locators, amount formula references and row arithmetic against `tests/boq_golden_set.json`, which is ignored by Git. The reviewed workbook hash must match `data/manifest.json` before either validation or evaluation.

## Sample material handling

The supplied NHAI material is for Hackathon use only. This repository does not include the sample PDFs, spreadsheets, crops or sample-derived golden sets. Follow the official submission channel's rules for any DPR-derived screenshot or excerpt; use synthetic artifacts in public material unless the official rules explicitly permit otherwise.
