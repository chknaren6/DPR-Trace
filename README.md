# DPR Trace

**Evidence-linked validation and engagement-grade assurance for document-heavy project review.**

DPR Trace is a prototype workbench for highway Detailed Project Report (DPR) appraisal. It is built around one principle:

> **Every result must be reproducible from cited source evidence and a versioned rule.**

The system extracts, cross-checks, reconciles and cites. A human reviewer verifies the evidence and makes the final decision. DPR Trace is therefore not an autonomous approval engine. It is an audit-friendly validation layer that makes repetitive document review faster, more consistent and easier to defend.

On top of that engine, the **Assurance Suite** works the way Big 4 audit, assurance, advisory and forensic teams run an engagement:

- ISA 320/450 materiality and a summary of audit differences;
- ISA 530 monetary-unit sampling with vouching;
- ISA 240/520 forensic analytics;
- a risk-rated issue register with management responses;
- maker-checker sign-off with review notes and a partner archive lock;
- a Merkle-sealed, hash-chained file that anyone can verify offline.

Its outputs are the deliverables an engagement team hands over: an Excel workpaper file and a report of factual findings.

![Engagement cockpit — synthetic engagement demo](docs/assets/assurance-cockpit.png)

## Contents

- [At a glance](#at-a-glance)
- [Assurance Suite](#assurance-suite)
- [Why this project exists](#why-this-project-exists)
- [How it works](#how-it-works)
- [What the current DPR implementation checks](#what-the-current-dpr-implementation-checks)
- [Who it can help](#who-it-can-help)
- [Adapting it to other projects](#adapting-it-to-other-projects)
- [Sample results](#sample-results)
- [Interfaces](#interfaces)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Batch validation and onboarding](#batch-validation-and-onboarding)
- [Repository map](#repository-map)
- [Docker](#docker)
- [Verification and evaluation](#verification-and-evaluation)
- [Limits and boundaries](#limits-and-boundaries)

## At a glance

- **Current implementation:** highway DPR appraisal across a Main Report, Schedule B and a cost-estimate workbook.
- **Inputs:** hash-pinned digital PDFs and XLSX workbooks described by a source manifest.
- **Outputs:**
  - cited check results, findings and review decisions;
  - schema-validated JSON and a review PDF;
  - an audit workpaper file (`.xlsx`) and a report of factual findings (`.pdf`);
  - a sealed proof-pack ZIP.
- **Decision model:** deterministic rules produce evidence-backed outcomes; reviewers confirm, dismiss or escalate findings.
- **Engagement layer:**
  - materiality and the summary of audit differences;
  - MUS sampling;
  - forensic analytics;
  - assertion coverage and the issue register;
  - maker-checker sign-off;
  - a tamper-evident ledger anchored to a Merkle content seal.
- **AI boundary:** optional LLMs only rephrase computed results and pass through an evidence verifier; they never decide outcomes.
- **Reusable pattern:** adaptable to other evidence-heavy reconciliation and review processes after domain-specific scope, extraction and rule work.

## Assurance Suite

The validation engine says *which cited values disagree*. The Assurance Suite answers the questions an engagement team asks next:

- *Does it matter?*
- *How much have we tested?*
- *What looks irregular?*
- *Who reviewed what?*
- *Can anyone prove the file was not changed afterwards?*

The methodology follows the ISAs and cites the matching ICAI Standards on Auditing. The engagement shape is **agreed-upon procedures with factual findings** (an ISRS 4400 / SRS 4400 analogue), so no opinion is expressed. Every figure is computed in integer paise from the persisted run; none is typed by hand or produced by an LLM.

Full formulas and design choices: [`docs/ASSURANCE_METHODOLOGY.md`](docs/ASSURANCE_METHODOLOGY.md).

| Capability | Standard | What it does |
| --- | --- | --- |
| **Engagement cockpit** | — | Seven RAG tiles (validation, materiality, sampling, forensics, assertions, review, integrity). Also a status pipeline (fieldwork → review → partner → archived), the risk heatmap, section sign-off progress and the content seal |
| **Materiality & SAD** | ISA 320 / 450 | Overall, performance and clearly-trivial materiality from the *cited* stated total. Every difference is classified factual, judgmental or projected and accumulated against PM and OM. A live **what-if** slider recomputes the thresholds on the server |
| **Monetary-unit sampling** | ISA 530 | Poisson reliability factors and AICPA expansion factors. Selection is seeded, systematic and **re-performable**, and the top stratum is examined in full. The team records vouching in the console; a Stringer bound gives the upper misstatement limit against tolerable misstatement |
| **Forensic analytics** | ISA 240 / 520 | Benford first-digit and first-two-digit tests (χ², z, **size-adjusted MAD**). Also approval-threshold avoidance (exact binomial), same-item-different-rate and number duplication |
| **Assertions & issue register** | ISA 315 / 500 | Rule → assertion coverage matrix. Each finding is rated High/Medium/Low by impact × pervasiveness, with a clickable heatmap and management responses (owner, target date) |
| **Review & sign-off** | ISA 220 / ISQM 1 | Preparer → reviewer per workpaper section, with segregation of duties enforced on the server. Review notes block sign-off until the raiser clears them. Partner sign-off needs a complete file, then **archives and locks** it (HTTP 409 on every later write) |
| **Sealed, chained file** | ISA 230 | An RFC 6962-style Merkle root over every run record, with per-record **inclusion proofs**. An append-only, hash-chained governance ledger anchored to that root; SQLite triggers refuse `UPDATE` and `DELETE`. `scripts/verify_seal.py` re-verifies a proof pack offline |
| **Roll-forward** | — | Compare two runs (DPR revision R1 → R2). Findings are matched by location fingerprint and classified resolved, persisting or new, with a clearance rate |
| **Deliverables** | ISRS 4400 | A 10-sheet **workpaper file** (lead schedule, issues, SAD, MUS sample with vouching columns, Benford, evidence index, ledger, tick-marks; Indian lakh/crore formats). A **report of factual findings** PDF, watermarked DRAFT until partner sign-off |
| **Console ergonomics** | — | Analyst identity (attributed in the ledger) and a **Ctrl+K command palette** over views, actions and findings |

### What the engagement demo finds

`scripts/generate_engagement_demo.py` builds a fully synthetic, engagement-scale project:

- 24 major bridges, 18 box culverts and 9 junctions;
- an estimate of **1,201 items** whose amounts are Benford-distributed by construction;
- planted anomalies documented in an `ANSWER_KEY.json`.

The validation run gives `PASS=1273 | FINDING=16 | NOT_ASSESSED=1` in about 0.4 s, with 3,711 evidence records and 5,021 sealed records. The suite then reports:

| Area | Result on the demo |
| --- | --- |
| Materiality | OM ₹10.50 Cr (2% of the cited ₹524.93 Cr stated total), PM ₹7.87 Cr, CT ₹52.5 L. Accumulated differences reach **108.7% of PM** (amber): two arithmetic misstatements (₹4.51 Cr over, ₹93.3 L under) plus a ₹3.12 Cr duplicate pair. Trivial items (₹12.50, ₹0.40, ₹1,250 footing) are listed but not accumulated |
| MUS | 90% confidence, n = 181, interval ≈ ₹2.90 Cr. About 160–170 distinct items (the seed includes the run id), of which about 60 are top-stratum, covering about 70% of book value |
| Forensics | Benford conforms (correctly, after size adjustment). **16 amounts just below the ₹5 lakh approval limit vs 4 just above (p = 0.006)**, the planted contract-splitting cluster. Fe500D steel priced 31.7% above its peers. ₹4,99,500 repeated ×4 |
| Issue register | 3 High / 6 Medium / 7 Low. The High observations are the unmatched major-bridge rows, rated systemic: the bridge absent from the Main Report, plus the span conflict that breaks R-CH-01 identity |
| Integrity | The seal and chain verify. Editing one evidence value or one ledger entry inside the proof pack makes `verify_seal.py` fail |

<table>
<tr>
<td width="50%"><img src="docs/assets/assurance-materiality.png" alt="Materiality and summary of audit differences"></td>
<td width="50%"><img src="docs/assets/assurance-forensics.png" alt="Forensic data analytics"></td>
</tr>
<tr>
<td width="50%"><img src="docs/assets/assurance-sampling.png" alt="Monetary-unit sampling with vouching"></td>
<td width="50%"><img src="docs/assets/assurance-signoff.png" alt="Review, sign-off, notes and hash-chained ledger"></td>
</tr>
</table>

### Assurance API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/runs/{id}/assurance` | Whole cockpit: tiles, materiality, SAD, sampling, forensics, assertions, register, state, seal, chain |
| GET | `/api/runs/{id}/assurance/sampling?confidence=&tolerable_inr=&expected_pct=&seed=` | Re-plan MUS with overrides (exploration only) |
| GET | `/api/runs/{id}/assurance/what-if?overall_pct=&performance_pct=` | Materiality sensitivity |
| GET | `/api/runs/{id}/ledger` · `/ledger/verify` | Ledger events; re-derive the seal and replay the chain from storage |
| GET | `/api/runs/{id}/seal` · `/seal/proof/{record_id}` | Merkle root; inclusion proof for one record |
| POST | `/api/runs/{id}/assurance/signoff` · `/notes` · `/notes/{nid}/respond` · `/notes/{nid}/clear` | Maker-checker workflow (422 on rule violations, 409 once archived) |
| POST | `/api/runs/{id}/assurance/mgmt-response` · `/assurance/vouch` | Management responses; MUS vouching results |
| GET | `/api/compare?base=&target=` | Roll-forward between two runs |
| GET | `/api/runs/{id}/export/workpaper.xlsx` · `/export/report.pdf` · `/proof.zip` | Engagement deliverables |

Every POST needs an `actor`, which is recorded in the ledger.

## Why this project exists

Large projects are often approved from a bundle of PDFs, schedules, spreadsheets, checklists and supporting evidence. Reviewers manually confirm that:

- the same asset or transaction appears in every document where it should appear;
- identifiers, locations, quantities, rates, totals and declared counts agree;
- calculations are internally consistent;
- required evidence is present rather than silently absent;
- every exception can be traced back to a page, table, row or workbook cell.

That work is slow, repetitive and difficult to audit. A finding that says only “the documents disagree” is not enough; a reviewer needs to know **which records disagree, where each value came from, which rule was applied and what remains undecided**.

DPR Trace addresses that problem with deterministic checks and evidence provenance. It reduces the manual search-and-compare work while preserving human accountability.

## How it works

```text
Configured PDFs / XLSX workbooks
        │
        ▼
Source manifest verification
SHA-256, source-role and page-count checks
        │
        ▼
Extraction adapters
PDF table rows with page/table/row/bbox provenance
Workbook cells with sheet/cell/formula provenance
        │
        ▼
Evidence ledger
SQLite persistence, append-only review events, FTS5 evidence search
        │
        ▼
Scope manifest + versioned rule packs
which sources, tables, cells and comparisons are in scope
        │
        ▼
Deterministic validation
PASS / FINDING / NOT_ASSESSED with evidence IDs and rule versions
        │
        ├──────────────► citation gate rejects unsupported evidence
        │
        ▼
Findings, deviation groups and review workspace
        │
        ├──────────────► optional LLM narration, verified against evidence
        │
        ▼
Assurance Suite
materiality & SAD · MUS sampling · forensic analytics · assertions & issue register
maker-checker sign-off · review notes · partner archive lock
        │
        ├──────────────► Merkle content seal + hash-chained governance ledger
        │
        ▼
Schema-validated JSON, review PDF, workpaper .xlsx, factual-findings PDF, sealed proof pack
```

### 1. Source versions are pinned before review

Every configured source is declared in [`data/manifest.json`](data/manifest.json) with its role, filename, SHA-256 hash and page count. Uploaded or local files that do not match the configured bytes are rejected before extraction. This prevents a review from accidentally mixing revisions.

### 2. Extraction produces evidence, not just text

The PDF adapters extract configured table segments with coordinate-aware provenance: raw value, normalized value, page, table, row, bounding box, extraction method and extraction-quality reason. The workbook adapter records worksheet, cell reference, displayed value, formula context and normalized numeric value.

That provenance is what allows the console to show the exact source crop or cell trail behind a result.

### 3. Scope is configuration, not hidden code

[`config/scope_manifest.yaml`](config/scope_manifest.yaml) declares:

- source roles such as `main_report` and `schedule_b`;
- table anchors, page ranges and start/stop markers;
- which two tables may be compared;
- declared-count groups;
- workbook scope;
- specification checks;
- checks that should report a coverage gap when their input corpus is absent.

This separation matters: the validation engine does not need to memorize one document’s values, and a new project with comparable inputs can often be represented by changing configuration rather than rewriting the whole pipeline.

### 4. Rules are deterministic and versioned

The rule packs in [`config/rules`](config/rules) define comparison behavior, rounding policy, severity policy, materiality thresholds and check metadata. A result is one of:

- **PASS** — the compared evidence satisfies the configured rule;
- **FINDING** — the rule confirms a discrepancy and links the supporting evidence;
- **NOT_ASSESSED** — the input, citation or extraction quality is insufficient, so the system abstains rather than guessing.

Coverage gaps are reported separately from real checks. For example, if no officer checklist exists in the source bundle, the completeness check says so instead of pretending the checklist was reviewed.

### 5. A citation gate runs before comparison outcomes are trusted

Before evidence is used, the system verifies source bytes, evidence hashes, page ranges, bounding-box bounds and raw-value presence. Citation failures produce `NOT_ASSESSED`; they do not become speculative findings.

### 6. Identity matching is deliberately conservative

For cross-document value comparisons, the field being tested is excluded from the identity basis. Unique row signatures can confirm a pair. Repeated signatures are paired only as sequence candidates when the row counts support that interpretation. Rows without counterparts become record-completeness findings rather than being silently dropped.

When two sources disagree, the system does not decide which document governs. It presents both cited values and leaves the governing-source decision to the reviewer.

For illustration: if two configured tables appear to describe the same structure but cite different chainages, R-CH-01 links the two rows, compares the normalized values, attaches the page/table/row evidence for both sides and creates a reviewable inconsistency only when the citation gate passes. If the rows cannot be matched confidently, that uncertainty is shown instead of being hidden.

### 7. Findings become a decision workflow

Each finding includes the following (the Assurance Suite then rates it in the issue register and carries it to a management response):

- impact type and severity under the configured policy;
- a drafted observation grounded in linked evidence, with ungrounded sections marked for officer input rather than fabricated;
- a suggested compliance action;
- review status and append-only officer decisions;
- links back to the underlying check result and evidence records.

**Deviation Intelligence** groups related findings into systemic patterns so a reviewer can prioritize the correction that clears the largest class of errors instead of processing isolated rows one at a time.

### 8. LLMs are assistive, never authoritative

An LLM may rephrase an executive brief, copilot answer or fix preview, but it cannot create a check result, confirm identity, choose a governing value, set severity or alter a verdict. Narration is filtered against an evidence allowlist; invented chainages, finding IDs, table references, counts or verdict language are removed or replaced before display. The interface always discloses the provider and whether the text is verified LLM narration or deterministic fallback.

## What the current DPR implementation checks

The reference implementation runs eight deterministic check families over configured digital-PDF table segments and the cost-estimate workbook:

| Rule | Check | Identity / evidence basis |
| --- | --- | --- |
| R-CH-01 | Chainage parity between report and schedule rows | Structure type + span; tested chainage field excluded |
| R-ST-01 | Span-arrangement parity | Structure type + chainage |
| R-PR-01 | Presence parity — a record exists in both documents | Structure type + chainage |
| R-CNT-01 | Declared totals vs each other and vs extracted detail-row counts | Citation-verified summary-table lines |
| R-COV-01 | Table coverage, row-sequence continuity and declared-nil verification | Per configured table |
| R-BOQ-01 / R-BOQ-02 | Quantity × rate recalculation, stated-total recomputation and duplicate item signatures | Worksheet cell evidence; integer-paise money math |
| R-CODE-01 | Specification compliance for codified parameter limits | Anchored parameter + clause citation |
| R-TXT-01 | Text-layer readability gate | Per document; scanned/rasterized pages are reported rather than silently skipped |

The current rule corpus is deliberately explicit about scope. R-CODE-01 covers only clauses codified in [`config/rules/r-code-01.yaml`](config/rules/r-code-01.yaml) and the scope manifest; it is not a complete engineering-code corpus.

## Who it can help

### Primary users today

| User | Problem | How DPR Trace helps |
| --- | --- | --- |
| Highway DPR appraisal officers | Hundreds of structure rows and workbook cells must be tied out across reports and schedules | Converts repetitive comparison into cited PASS/FINDING results and a review queue |
| Infrastructure and design reviewers | Errors can hide in absent rows, inconsistent counts and small arithmetic drift | Separates confirmed inconsistencies from evidence gaps and unresolved identity questions |
| Engineering consultants preparing DPRs | Internal quality checks often happen late and manually | Provides a repeatable pre-submission consistency check with exportable evidence |
| Public-project audit and quality teams | Findings need defensible provenance | Preserves source hashes, exact locations, rule versions, review decisions and exports |
| Estimation and commercial reviewers | Quantity/rate and total errors are easy to miss in large spreadsheets | Recalculates configured workbook rows with integer-paise arithmetic and materiality thresholds |
| Big 4 infrastructure advisory and project-assurance teams | Independent DPR / estimate reviews for lenders, authorities and PPP sponsors must be scoped, sampled, reviewed and defensible | Materiality from the cited estimate, re-performable MUS, an issue register with management responses, and a workpaper file and factual-findings report built from the run |
| Forensic, integrity and investigations teams | Contract splitting, rate inflation and duplicated items hide in thousands of estimate lines | Benford (size-adjusted), approval-threshold avoidance, same-item-different-rate and duplication tests, each tied to cited cells |
| Engagement quality and risk management | Review evidence must show who prepared, who reviewed, and that nothing changed after sign-off | Server-enforced segregation of duties, review notes, partner archive lock and a Merkle-sealed hash chain verifiable offline |

### Teams outside highways

The reusable idea is broader than roads: **pin the evidence, define what may be compared, run deterministic checks, cite every result and keep the human decision visible**.

That pattern is useful wherever organizations reconcile structured or semi-structured documents:

- **Finance firms and finance operations teams** — reconcile invoices, purchase orders, receipts, payment files, loan documents, valuation workbooks or ledger extracts; detect missing records, duplicates, inconsistent identifiers, rounding drift and unexplained total breaks.
- **Large audit, assurance and advisory organizations.** Tie client workpapers back to source documents, validate evidence packs, compare financial-statement schedules with supporting files, preserve reviewer decisions and produce defensible review trails. The Assurance Suite already implements the engagement layer for DPR work: materiality, sampling, forensics, sign-off and a sealed file.
- **Procurement and grants teams** — compare bids, contracts, pricing schedules, deliverable lists and compliance attestations before award or payment.
- **Insurance and lending operations** — check applications against supporting evidence, calculation sheets and approval checklists while keeping exceptions reviewable.
- **Regulated reporting teams** — verify that figures and required disclosures are consistent across forms, annexes and calculation workbooks, with explicit `NOT_ASSESSED` states when evidence is unavailable.
- **Engineering and asset-management programs beyond highways** — reconcile asset schedules, design tables, specifications, cost estimates and change-control documents.

These are adaptation paths, not claims that the current highway rule pack already implements those domains.

## Adapting it to other projects

DPR Trace is not yet a generic no-code validation platform. The portable asset is its architecture and workflow. Adapting it means configuring the evidence scope and codifying the rules for the new domain.

### What carries over directly

- hash-pinned source inventories;
- provenance-first extraction and evidence modeling;
- deterministic PASS / FINDING / NOT_ASSESSED outcomes;
- conservative identity matching;
- scope-relative absence checks;
- integer-minor-unit money arithmetic (paise in the current implementation);
- versioned rules and severity policy;
- append-only review decisions;
- schema-validated JSON plus PDF and proof-pack exports;
- verified, optional LLM narration;
- synthetic defect-seeding and regression-test methodology.

### What usually needs adaptation

1. **Inventory the source bundle.** Define roles, filenames, hashes and page counts in a project-specific source manifest.
2. **Declare the review scope.** Identify the relevant PDF tables, page anchors, worksheet names, row roles and comparison groups in a new scope manifest.
3. **Codify domain rules.** Express tolerances, required fields, comparator logic, materiality thresholds and severity policy. New domains may need new rule modules in addition to YAML configuration.
4. **Add or adjust extraction adapters.** The current adapters target anchored digital-PDF tables and XLSX workbook structures. Other inputs — scanned forms, CSV exports, API data, Word files or industry-specific CAD/GIS artifacts — need suitable adapters.
5. **Define reviewer vocabulary.** Impact types, severity names, decision states, observation templates and export formats should match the organization’s review methodology.
6. **Validate before trusting it.** Build a small hand-checked control set, seed known defects, measure recall and false positives, and document what the adapted system does not cover.

### Example adaptation: finance operations

A finance firm could use the same backbone to compare invoice PDFs, purchase-order exports, receipt confirmations and payment workbooks. Natural checks include presence parity, duplicate line-item signatures, quantity/amount recomputation, stated-total reconciliation, missing approval evidence and version mismatch detection. The main adaptation work would be document layout extraction, finance-specific matching keys, currency/rounding policy and internal-control severity definitions.

### Example adaptation: audit and advisory work

A large professional-services organization could use it as an evidence-linked workpaper assistant. It would tie a client schedule to source contracts or ledgers, verify that referenced evidence exists, compare control attributes across documents, retain reviewer disposition and export a review package.

Much of the engagement layer is already in place, because `dpr_trace.assurance` works on any run with a monetary population:

- materiality and the SAD;
- MUS;
- forensic tests;
- the issue register;
- sign-off and archive lock;
- the sealed file;
- the workpaper and report deliverables.

The main adaptation work would be client-specific source onboarding, engagement-specific rule packs and assertion maps, firm methodology parameters in `engagement.yaml`, SSO-bound identity, secure deployment and integration with existing workpaper systems.

### Where adaptation is a poor fit

DPR Trace is not the right tool when the task requires unrestricted semantic interpretation, judgment about legal or accounting sufficiency, extraction from mostly unanchored free text, or automated final approval. It is strongest when a reviewer can define repeatable evidence locations, comparison rules and disposition criteria.

## Sample results

Reference run: NH-753B Main Report + Schedule B + cost-estimate workbook.

**150 real checks + 1 coverage gap, approximately 10 seconds: 138 PASS · 12 findings** — 322 evidence records across 22 tables, 249 structure rows and 138 pages. All figures are derived from `stats.run_stats()`; [`scripts/print_run_stats.py`](scripts/print_run_stats.py) reprints them from the persisted run package.

The findings are real properties of the sample documents:

- 5 minor intersections in Schedule B §3.1.2 absent from Main Report Table 6-15 — Major, Record-Completeness;
- 4 declared-count conflicts between Main Report Table 6-8 and Schedule B §7.7, including an 11-PUP declaration contradicting the same report’s 12 detail rows — Major;
- 2 chainage candidate conflicts with 5 m deltas, held as `PENDING_OFFICER_ASSESSMENT`;
- 1 stated BOQ total off by 2 paise (₹0.02) versus the recomputed item sum — Minor under the configurable cap in [`config/rules/r-boq-02.yaml`](config/rules/r-boq-02.yaml).

The remaining coverage gap is R-COMP-01: no officer completeness checklist exists in the configured sources. It is disclosed separately and never counted as a passed or failed check.

The private sample documents are not committed to this repository. Use the synthetic demo below if you do not have the authorized sample archive.

## Interfaces

### Web console — primary interface

The FastAPI backend in [`src/dpr_trace/server.py`](src/dpr_trace/server.py) serves a dependency-free HTML/JavaScript console with no frontend build step:

- **Dashboard** — verdict, key metrics and expandable findings with cited source crops;
- **Findings** — officer review workspace with filters, evidence and persisted decisions;
- **Evidence** — check-result drill-down and FTS5 evidence search;
- **Deviation Intelligence** — deterministic grouping, executive brief and fix previews;
- **Drawing scan** — assistive text/graphic region triage, not engineering drawing interpretation;
- **Copilot** — citation-first question answering over run evidence;
- **Export** — schema-validated JSON, review PDF, sealed proof-pack ZIP, the workpaper file and the factual-findings report;
- **Assurance** — engagement cockpit, materiality & SAD (with what-if), audit sampling with vouching, forensic analytics, issue register with heatmap and management responses, review & sign-off with notes / ledger / inclusion proofs, and roll-forward;
- **Identity and command palette** — set your name and role at the top right (every governance action is attributed); press **Ctrl+K** (or `/`) to jump to any view, finding or export;
- **Portfolio / New validation** — multi-run comparison and hash-verified upload-to-run flow;
- **Methodology & data** — pipeline, rule catalog, coverage, analytics, reconciliation funnel and provenance.

### Streamlit workbench — legacy interface

[`src/dpr_trace/app.py`](src/dpr_trace/app.py) remains available as a secondary interface. It shares the same validation engine, storage layer and export code; it does not implement a separate validation path.

## Quick start

### Prerequisites

- Python 3.12 or newer;
- optionally, Tesseract OCR for the experimental drawing-crop OCR feature; without it, that path abstains visibly;
- Docker, if using the container deployment.

### Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e .
```

### Option A — the engagement demo (recommended)

This needs no private documents. It generates the engagement-scale synthetic project, validates it and opens the console with the Assurance Suite populated:

```bash
python scripts/generate_engagement_demo.py --run
cd engagement_demo
PYTHONPATH=../src uvicorn dpr_trace.server:app --port 8000
```

1. Open `http://127.0.0.1:8000/#/engagement`.
2. Set an identity at the top right. The team in `config/engagement.yaml` (Asha Rao, preparer; Vikram Shah, reviewer; Meera Nair, partner) is offered as one-click choices.
3. Vouch a few sampled items, raise and clear a review note, sign the sections off as preparer and then as reviewer, and dispose the findings.
4. Sign as partner and watch the file lock.

The same deliverables can be produced headlessly:

```bash
python scripts/validate_run.py \
  --input-dir engagement_demo/input \
  --manifest engagement_demo/data/manifest.json \
  --scope engagement_demo/config/scope_manifest.yaml \
  --rule-pack engagement_demo/config/rules/r-ch-01.yaml \
  --boq-rule engagement_demo/config/rules/r-boq-01.yaml \
  --boq-integrity-rule engagement_demo/config/rules/r-boq-02.yaml \
  --span-rule engagement_demo/config/rules/r-st-01.yaml \
  --coverage-rule engagement_demo/config/rules/r-cov-01.yaml \
  --presence-rule engagement_demo/config/rules/r-pr-01.yaml \
  --count-rule engagement_demo/config/rules/r-cnt-01.yaml \
  --spec-rule engagement_demo/config/rules/r-code-01.yaml \
  --boq-file "engagement_demo/input/Synthetic Engagement Cost Estimate.xlsx" \
  --database engagement_demo/.dpr_trace/cli.sqlite \
  --output-dir engagement_demo/runs \
  --assurance
```

`--assurance` writes `workpaper.xlsx`, `factual_findings.pdf`, `seal.json` and `assurance.json` next to the review package. Download a proof pack from the console, then verify it offline:

```bash
python scripts/verify_seal.py dpr-trace-proof-<run_id>.zip --record <finding_id>
```

### Option B — the minimal synthetic demo

This path also needs no private sample documents:

```bash
python scripts/generate_synthetic_demo.py
python scripts/validate_run.py \
  --input-dir synthetic_demo/input \
  --manifest synthetic_demo/data/manifest.json \
  --scope synthetic_demo/config/scope_manifest.yaml \
  --rule-pack synthetic_demo/config/rules/r-ch-01.yaml \
  --boq-rule synthetic_demo/config/rules/r-boq-01.yaml \
  --boq-integrity-rule synthetic_demo/config/rules/r-boq-02.yaml \
  --boq-file "synthetic_demo/input/Synthetic Cost Estimate.xlsx" \
  --database synthetic_demo/.dpr_trace/dpr_trace.sqlite \
  --output-dir synthetic_demo/runs
cd synthetic_demo
PYTHONPATH=../src uvicorn dpr_trace.server:app --port 8000
```

Open `http://127.0.0.1:8000`. The generated project exercises the same pipeline with labelled synthetic inputs; expected CLI output is `PASS=4 | FINDING=3 | NOT_ASSESSED=2`. In run statistics, that is 7 real checks (4 passing and 3 findings) plus 2 separately reported coverage gaps.

To use the legacy interface instead:

```bash
cd synthetic_demo
PYTHONPATH=../src streamlit run ../src/dpr_trace/app.py
```

### Option C — run the NH-753B reference sample

This requires the authorized sample archive, which is intentionally excluded from Git:

```bash
python scripts/prepare_sample.py "/path/to/downloaded-sample.zip" --include-inventory
python scripts/validate_run.py \
  --input-dir sample_data/private \
  --boq-file "sample_data/private/Cost Estimate - Road works (R4) (15.09.2026).xlsx"
uvicorn dpr_trace.server:app --port 8000
```

Then open `http://127.0.0.1:8000`.

`prepare_sample.py` extracts only hash-listed files and stops on a hash mismatch. `validate_run.py` persists the SQLite ledger and writes `runs/<run_id>/review_package.json` plus `review_package.pdf`.

For the legacy workbench:

```bash
streamlit run src/dpr_trace/app.py
```

Set `DPR_TRACE_PROJECT=/path/to/project` before starting either interface to point it at a different project directory containing `data/` and `config/`. If the project's `config/engagement.yaml` exists, it sets the engagement methodology parameters:

- engagement id and team;
- materiality percentages and rationale;
- sampling confidence and expected misstatement;
- forensic approval thresholds.

Without that file, the documented defaults apply.

## Configuration

Copy [`.env.example`](.env.example) to `.env` for local configuration. `.env` is gitignored, and real environment variables take precedence over file values. Everything is optional: with no LLM key configured, validation and deterministic narration still run.

| Variable | Purpose |
| --- | --- |
| `DPR_TRACE_PROJECT` | Project directory containing `data/` and `config/`; defaults to the current directory |
| `DPR_TRACE_DATA` | Optional override for the manifest directory inside the project |
| `LLM_PROVIDER` | `deterministic`, `gemini`, `openai`, `ollama` or auto-selection |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | Gemini narration through the OpenAI-compatible endpoint |
| `OPENAI_API_KEY` / `LLM_MODEL` | OpenAI narration |
| `OLLAMA_HOST` / `OLLAMA_MODEL` | Local Ollama narration without an API key |
| `DPR_TRACE_TESSERACT_CMD` | Optional path to a Tesseract binary not on `PATH` |

The LLM layer only rephrases computed results. Provider identity, model, key state and fallback reason are disclosed in the interface.

## Batch validation and onboarding

```bash
python scripts/batch_validate.py --projects-root /path/to/projects
python scripts/propose_manifest.py "/path/to/new-schedule.pdf"
```

- `batch_validate.py` validates each project folder with its own manifest, scope and database, then writes `portfolio_summary.json`.
- `propose_manifest.py` scans a new PDF’s text layer for table captions and drafts scope-manifest entries for human review. It accelerates onboarding; it does not eliminate the need to verify anchors and rules.

## Repository map

```text
config/
  scope_manifest.yaml       project scope, anchors, comparisons and coverage declarations
  rules/                    versioned rule packs and severity policy
  engagement.yaml           (optional, per project) engagement methodology parameters
data/
  manifest.json             hash-pinned source inventory
docs/
  ASSURANCE_METHODOLOGY.md  ISA-aligned materiality, MUS, forensics, sign-off and seal design
  CONCEPT_NOTE.md           concise problem/solution note
  TECHNICAL_DOC.md          deeper architecture and verification notes
evaluation/                 adversarial evaluation and benchmark reports
schemas/
  review_package_v1.json    portable review-package JSON Schema
scripts/                    validation, onboarding, evaluation, benchmark and demo utilities
  generate_engagement_demo.py  engagement-scale synthetic project with an answer key
  verify_seal.py               offline proof-pack verification (seal + ledger + inclusion)
src/dpr_trace/
  assurance/                engagement layer: seal, materiality, sampling, forensics,
                            assertions, workflow, roll-forward, cockpit, workpaper, report
  adapters/                 PDF/workbook/drawing input adapters
  extractors/               low-level PDF extraction and rendering
  llm/                      provider selection, narration and evidence verifier
  rules/                    deterministic check implementations
  web/                      FastAPI-served console assets
  validation.py             validation orchestration
  storage.py                SQLite ledger, migrations, review events, governance chain and search
  deviation.py              deterministic finding grouping and fix previews
  export.py                 JSON/PDF/proof-pack serialization
tests/                      unit and integration regression tests
```

## Docker

```bash
docker compose up --build
```

The console is exposed at `http://127.0.0.1:8000`; SQLite state persists in a named volume. The container is configured with a read-only root filesystem, dropped capabilities and no-new-privileges. This is still a local prototype deployment, not a production multi-tenant service.

## Verification and evaluation

After installing the project dependencies:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v   # 104 test cases
python scripts/seeded_defect_eval.py                      # adversarial robustness evaluation
```

With the authorized sample extracted and a persisted local run available, these additional checks reprint and reproduce the reference figures:

```bash
PYTHONPATH=src python scripts/print_run_stats.py          # reprint persisted sample-run numbers
python scripts/benchmark_pipeline.py --repeats 3          # throughput benchmark
```

Tests that depend on the private persisted sample package skip cleanly when that package is not available locally.

`tests/test_assurance.py` (27 cases) runs the Assurance Suite end to end against a freshly generated engagement demo. It covers:

- Poisson factors against the AICPA tables, the sample-size formula, selection reproducibility and seed sensitivity, and Stringer-bound behaviour;
- χ² and binomial tails, and the planted forensic signals;
- integer-paise materiality and SAD classification;
- Merkle determinism and inclusion proofs;
- chain tamper detection (`GENESIS_MISMATCH`, `BROKEN_LINK`, `ENTRY_TAMPERED`) and the SQLite append-only triggers;
- every segregation-of-duties and partner-gate rule, and the archive lock across the API (409);
- offline verification of an exported proof pack, before and after tampering;
- graceful abstention on runs without an estimate and on 100%-examination plans.

### Adversarial evaluation

[`scripts/seeded_defect_eval.py`](scripts/seeded_defect_eval.py) generates 150 complete project variants — 120 with planted defects and 30 clean — and runs each through the same validation engine used by the application. The report in [`evaluation/seeded_defect_report.md`](evaluation/seeded_defect_report.md) records:

- **100% recall**: 208/208 planted defects detected across 9 defect types, including specification violations and scanned pages;
- **100% precision**: 0 false findings over 590 clean checks;
- approximately **37 ms per generated variant**.

This demonstrates that the configured checks generalize beyond memorized sample values. It does not prove coverage of every possible document layout or domain rule.

### Benchmark

[`evaluation/benchmark_report.md`](evaluation/benchmark_report.md) records a mean validation time of **9.7 seconds** for the real 138-page package on one CPU — approximately 14.3 pages/s and 15.6 checks/s. Streaming the 70-sheet workbook reduced the workbook phase substantially compared with the earlier non-streaming implementation.

### Hand-checked control set

A private hand-checked control set covers 28 chainage fields and 51 BOQ cells, with 79/79 correct locally. Sample-derived golden files are intentionally excluded from Git under the source-material use restriction. The control set covers those 79 cells only; remaining outputs are produced by the same deterministic adapter and matcher path but are not individually hand-verified.

## Limits and boundaries

DPR Trace is a strong validation prototype, but its limits are explicit:

- **Human accountability remains.** The system drafts observations and organizes evidence; it does not approve, reject or certify a project.
- **The completeness checklist is absent in the reference bundle.** R-COMP-01 therefore reports a coverage gap rather than a substantive result.
- **Specification coverage is partial.** R-CODE-01 checks only codified clauses in its rule pack and scope configuration, not a complete regulatory or engineering standards corpus.
- **Absence proofs are scope-relative.** They mean “not found in the configured anchored segments,” not “absent anywhere in the entire document.”
- **Digital text layers matter.** Scanned or rasterized pages are detected and reported; OCR is optional and assistive rather than a guarantee of table accuracy.
- **Clause retrieval is keyword-based.** It is not semantic legal or standards retrieval.
- **Drawing interpretation is incomplete.** Drawing-region triage is a detection aid, not full engineering drawing understanding.
- **No live external integration is included.** There is no production integration with government systems, ERPs, document-management platforms or workpaper systems in this prototype.
- **Local deployment model.** The Docker setup is suitable for local evaluation, not as a hardened multi-user production service.
- **No autonomous decision-making.** LLMs, embeddings, copilots and assistive detection surfaces cannot confirm identity, set severity, choose governing values or alter outcomes.
- **No opinion, no assurance conclusion.** The Assurance Suite produces factual findings and indicators. Whether the estimate is materially misstated, whether a forensic signal is irregular, and whether the sample supports reliance stay with the engagement team and partner.
- **Identity is self-declared in the prototype.** Sign-offs are attributed to the name set in the console. A deployment must bind identity and roles to firm SSO before segregation of duties means anything.
- **The ledger is tamper-evident, not tamper-proof.** Someone with database access could rewrite the whole chain, but not without changing the head hash recorded in any proof pack exported earlier. Keep exported packs outside the system.
- **Sampling evaluates; it does not vouch.** MUS bounds the differences the team records against measurement books and schedules of rates. The suite does not read those documents.

For the engagement methodology, see [`docs/ASSURANCE_METHODOLOGY.md`](docs/ASSURANCE_METHODOLOGY.md). For deeper implementation detail, see [`docs/TECHNICAL_DOC.md`](docs/TECHNICAL_DOC.md). For the concise project narrative, see [`docs/CONCEPT_NOTE.md`](docs/CONCEPT_NOTE.md).
