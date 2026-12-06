# DPR Trace

An evidence-linked validation workbench for highway DPR appraisal. The prototype is built around one rule: **every result must be reproducible from cited source evidence and a versioned rule.** It extracts, cross-checks and cites; the officer verifies and decides.

## What it checks

Six deterministic check families run over one evidence model on configured digital-PDF table segments and the cost-estimate workbook:

| Rule | Check | Identity basis |
| --- | --- | --- |
| R-CH-01 | Chainage parity between report and schedule rows | structure type + span (tested field excluded) |
| R-ST-01 | Span-arrangement parity | structure type + chainage |
| R-PR-01 | Presence parity — record exists in both documents | structure type + chainage |
| R-CNT-01 | Declared totals vs each other and vs extracted detail-row counts | summary-table lines, citation-verified |
| R-COV-01 | Table coverage: row-sequence continuity, declared-nil verification | per-table |
| R-BOQ-01 / R-BOQ-02 | Quantity × rate recalculation at displayed precision; stated-total recomputation and duplicate items | worksheet cell evidence |

Unmatched rows surface as Record-Completeness findings — they are never silently dropped. Confirmed presence/count/arithmetic failures classify **Major** under the versioned prototype severity policy; chainage conflicts on sequence-candidate pairs stay `PENDING_OFFICER_ASSESSMENT` because the system cannot confirm which source governs.

## Evidence model

- Manifest-scoped ingestion: every source is SHA-256 + page-count verified; unknown bytes are rejected before extraction.
- Coordinate-aware extraction across 22 anchored table segments: raw value, normalized metres, page/table/row, exact cell bbox, row context, extraction method and quality reason.
- Rule-specific matching: the tested field is always excluded from identity. Unique pairs confirm; repeated signatures pair only as sequence candidates at equal row counts.
- A citation gate runs before every comparison: source bytes, evidence hashes, page ranges, bbox bounds and raw-value presence. Failures yield `NOT_ASSESSED`, never a guessed finding.
- Every finding carries a template-drafted observation — deficiency, both values, both cited locations, suggested compliance action — marked for officer approval.
- Runs persist to SQLite (append-only review events, FTS5 evidence search) with per-phase profiling (pages/tables/rows/phase seconds); exports are schema-validated JSON and PDF.

## Sample run (NH753B: Main Report + Schedule B + cost estimate)

**145 checks + 2 coverage gaps, ~21 s: 133 PASS · 12 findings** — 319 evidence records across 22 tables / 249 structure rows / 138 pages. All counts come from `stats.run_stats()`; `scripts/print_run_stats.py` reprints them from the persisted run package.

The findings are real properties of the sample documents:

- 5 minor intersections in Schedule B §3.1.2 absent from Main Report Table 6-15 (Major, Record-Completeness)
- 4 declared-count conflicts between MR Table 6-8 and SB §7.7, including the report's 11-PUP declaration contradicting its own 12 detail rows (Major)
- 2 chainage candidate conflicts, 5 m deltas, pending officer identity review
- 1 stated BOQ total off by 2 paise (₹0.02) vs the recomputed item sum — **Minor** under the officer-configurable materiality cap in `config/rules/r-boq-02.yaml` (all money math in integer paise)

The 2 coverage gaps are code-compliance and checklist checks that abstain with documented reasons — no clause text or checklist exists in the sources. They are reported separately, never counted as checks.

## Web console (primary interface)

FastAPI backend (`dpr_trace.server`) serving a dependency-free dark UI — plain HTML/JS, no build step, everything read from the run ledger:

- **Dashboard** — validation verdict, KPIs, and the findings board: every finding expands to its cited source-row crops, drafted observation and officer decision form.
- **Findings** — officer review workspace with status/severity filters and persisted decisions.
- **Evidence** — check-result drill-down with cited PDF crops, FTS5 search over the evidence register.
- **Deviation Intelligence** — deterministic grouping, executive brief, fix previews with optional verified LLM narration.
- **Drawing scan**, **Copilot**, **Export** (JSON/PDF/proof pack), **Portfolio**, and **New validation** (hash-verified upload → run).
- **Methodology & data** (`/docs.html`) — the separate reference screen: pipeline, rule catalog, check coverage, run analytics/EDA charts, reconciliation funnel with absence proofs, full SHA-256 provenance and stated limits.

The sidebar LLM card always discloses provider/model/key state — deterministic fallback is labelled, never dressed as LLM output.

## Streamlit workbench (legacy)

`src/dpr_trace/app.py` remains as a secondary interface with the same eight views; it shares the pipeline, storage and export code with the console.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
python scripts/prepare_sample.py "/path/to/downloaded-sample.zip" --include-inventory
python scripts/validate_run.py \
  --input-dir sample_data/private \
  --boq-file "sample_data/private/Cost Estimate - Road works (R4) (15.09.2026).xlsx"
uvicorn dpr_trace.server:app          # console → http://127.0.0.1:8000
# or the legacy workbench:
streamlit run src/dpr_trace/app.py    # → http://127.0.0.1:8501
```

`prepare_sample.py` extracts only hash-listed files. `validate_run.py` writes `runs/<run_id>/review_package.{json,pdf}` plus the SQLite ledger. Set `DPR_TRACE_PROJECT=/path/to/project` to run either UI against a different project directory without relaunching elsewhere.

## Configuration (`.env`)

Copy `.env.example` to `.env` — it is gitignored, and real environment
variables always win. Everything is optional; with none set, the app is
fully deterministic.

- `DPR_TRACE_PROJECT` — project directory containing `data/` + `config/` (default `.`).
- `LLM_PROVIDER` — `deterministic` | `gemini` | `openai` | `ollama`. Unset = auto: `GEMINI_API_KEY` wins, then `OPENAI_API_KEY`, else deterministic.
- `GEMINI_API_KEY` (+ optional `GEMINI_MODEL`, default `gemini-3.5-flash-lite`) — narrates via Google's OpenAI-compatible endpoint.
- `OPENAI_API_KEY` (+ optional `LLM_MODEL`, default `gpt-4o-mini`).
- `OLLAMA_HOST` / `OLLAMA_MODEL` — local narration, no key needed.

LLMs only ever **rephrase** computed results — the evidence verifier
rejects any narrated claim (chainage, finding ID, table, count) not in the
run package, and the UI badge always says which provider wrote the text.

## Batch mode and onboarding

```bash
python scripts/batch_validate.py --projects-root /path/to/projects
python scripts/propose_manifest.py "/path/to/new-schedule.pdf"
```

`batch_validate.py` validates every project folder (each with its own manifest/scope/database) and writes `portfolio_summary.json`. `propose_manifest.py` scans a new PDF's text layer for table captions and drafts scope-manifest entries for officer review — new-DPR onboarding in minutes rather than hand-written YAML.

## Synthetic demo

```bash
python scripts/generate_synthetic_demo.py
cd synthetic_demo
PYTHONPATH=../src uvicorn dpr_trace.server:app      # or: streamlit run ../src/dpr_trace/app.py
```

Produces a fully synthetic labelled project — generated PDFs, workbook and config — exercising the same pipeline (expected: 4 `PASS`, 3 `FINDING` across 7 real checks, + 2 coverage gaps). `synthetic_demo/` and `sample_data/` are excluded from Git.

## Docker

```bash
docker compose up --build   # web console on http://127.0.0.1:8000
```

Local prototype deployment bound to loopback; SQLite state persists in a volume. Not a production NHAI service.

## Verification

```bash
PYTHONPATH=src python -m unittest discover -s tests -v   # 75 tests
python -m ruff check src tests scripts
PYTHONPATH=src python scripts/print_run_stats.py          # reprint run numbers from the persisted package
```

A private hand-checked control set (28 chainage fields, 51 BOQ cells) scores 28/28 and 51/51 locally; sample-derived golden files are intentionally excluded from Git under the Hackathon material-use restriction. The control set covers those 79 cells only — the remaining check outputs are produced by the same deterministic adapter + matcher path but are not individually hand-verified.

## Status

**Done and verified** (all counts from `run_stats()`, reproducible via `scripts/print_run_stats.py`): deterministic pipeline for the NH-753B sample — 145 checks + 2 coverage gaps, 133 PASS / 12 findings; integer-paise BOQ math; deviation grouping with executive brief + fix previews; internal-contradiction detection (declared count vs same-document detail rows); scope-relative absence proofs; batch portfolio comparison against a fully synthetic project; **live LLM narration verified end to end** — provider → `narrator` → `sanitize_narration` → UI on three surfaces (executive brief, copilot answers, fix previews), with the sidebar status card + Test-LLM panel proving the verifier strips invented chainages/finding IDs/verdicts sentence by sentence; Docker deployment; 75 tests green; ruff clean.

**Known limits, stated honestly**: the two coverage gaps abstain because no clause corpus or officer checklist exists in the sources; when no key is configured the UI says `Deterministic narration` plus the reason — never a silent template dressed as LLM output; OCR abstains when tesseract is not installed; clause lookup is keyword match, not semantic retrieval; absence proofs cover anchored segments only, never the whole document.

**Before submission**: capture the 5 screenshots + 2-minute video listed in `submission_assets/README.md`, export the demo proof pack, and either set `GEMINI_API_KEY`/`OPENAI_API_KEY` for live LLM narration or demo the deterministic layer as-is.

## Boundaries

No LLM, embeddings or autonomous agent decides any result — assistive surfaces (drawing-region detection, FTS5 search, citation-only copilot, template observation drafting, optional LLM narration behind the evidence verifier) read run data but cannot confirm identity, set severity or alter outcomes. Not implemented: full drawing interpretation, IRC/MoRTH clause verification (no clause text in sources — abstains), schedule-to-BOQ quantity reconciliation, live NHAI integration.
