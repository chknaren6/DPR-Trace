# DPR Trace

An evidence-linked validation module for selected DPR technical schedules. The prototype is built around one rule: **every result must be reproducible from cited source evidence and a versioned rule.** It supports review; it does not decide which conflicting source governs.

## What works in this prototype

- Manifest-scoped PDF ingestion with SHA-256 and page-count verification. A changed source file is rejected until a new source version and scope are configured.
- Coordinate-aware chainage extraction from configured, anchored table segments. Evidence retains the raw value, normalized metres, page, table/row, exact value bounding box, row context crop, extraction method and quality reason.
- Rule-specific structure matching from `config/rules/r-ch-01.yaml`. Chainage is explicitly excluded from identity. Available identity fields are evaluated per pair; repeated LVUP identities remain candidate matches, and ambiguous rows are not silently paired as confirmed.
- Deterministic R-CH-01 comparison with citation and two-source cardinality gates. A broken source hash, page, value citation or bounding box blocks assessment.
- Coverage results for checks that were not run, a conservative prototype severity policy, officer review events, an optional FTS5 evidence search, and portable JSON/PDF review exports.
- Optional page discovery that suggests likely table pages from text-layer signals. It never changes the configured scope automatically.

No LLM, embeddings or autonomous agents are in the sample validation path. Structured extraction feeds bounded Python components: Adapter → Matcher → Checker → Presenter. Semantic retrieval may be explored offline later; it cannot confirm identity or determine a check result.

## Current scope

R-CH-01 cross-document chainage checking is the only implemented technical rule. The sample scope is declared in `config/scope_manifest.yaml`; source filenames, hashes and page counts are declared in `data/manifest.json`; identity and matching policy are declared in `config/rules/r-ch-01.yaml`.

The cost-estimate workbook is recorded in the local source inventory with its hash and worksheet names, but it is not loaded into a validation run and BOQ arithmetic is not implemented. Completeness and code compliance are `NOT_ASSESSED` unless a source-defined checklist or exact clause text/version is configured. The code-compliance verdict remains abstained when its reference is absent.

Severity is not inferred from chainage distance. Candidate-match conflicts remain pending officer assessment. The policy at `config/rules/severity_policy_prototype_v1.0.md` is prototype-owned and is not NHAI-approved.

## Validation records and exports

SQLite stores source files, evidence, check runs, results, findings and review events. Review events are append-only; a later event can refer to the event it supersedes. A reviewer decision and its event are written atomically. FTS5 is only a workbench search aid; the same search falls back to SQLite `LIKE` if FTS5 is unavailable.

The Portable Review Package is validated against `schemas/review_package_v1.json` before JSON or PDF export. It is a self-contained review artifact, not an NHAI ingestion contract or a live integration.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
python scripts/prepare_sample.py "/path/to/downloaded-sample.zip"
streamlit run src/dpr_trace/app.py
```

Upload the PDF files declared in `data/manifest.json`. The app verifies their hashes before it allows a validation run. The `sample_data/private/` directory, local database and private sample golden set are excluded from Git.

## Local Docker run

```bash
docker compose up --build
```

Open `http://127.0.0.1:8501`. The app is bound to loopback for local demonstration. SQLite state persists in the configured Docker volume; source PDFs are processed from the upload request and are not copied into the database. This is a local prototype deployment, not a production NHAI service.

## Verification

The committed suite uses synthetic PDFs only:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

For local sample evaluation, hand-check the extracted fields into `tests/golden_set.json` and compare an exported JSON package:

```bash
python scripts/evaluate_golden_set.py /path/to/review-package.json
```

That sample-derived golden file is intentionally ignored by Git under the Hackathon sample-use restriction. The evaluator prints extraction and page/table/row reference counts with denominators; it does not turn those results into general accuracy claims.

## Sample material handling

The supplied NHAI material is for Hackathon use only. This repository does not include the sample PDFs, spreadsheets, crops or a sample-derived golden set. Follow the official submission channel's rules for any DPR-derived screenshot or excerpt; use synthetic artifacts in public material unless the official rules explicitly permit otherwise.
