<div align="center">

# DPR Trace

**Evidence-linked validation and engagement-grade assurance for infrastructure project reviews**

*Every number traces to a page or a cell. Every sign-off is chained. Every file verifies offline.*

<p>
<img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white">
<img alt="FastAPI workspace" src="https://img.shields.io/badge/workspace-FastAPI-009688?logo=fastapi&logoColor=white">
<img alt="Version 0.3.0" src="https://img.shields.io/badge/version-0.3.0-1F2A44">
<img alt="104 tests" src="https://img.shields.io/badge/tests-104-2EA44F">
<img alt="ISA and SA aligned" src="https://img.shields.io/badge/methodology-ISA%20%2F%20SA%20aligned-B08D57">
<img alt="Deterministic decisions" src="https://img.shields.io/badge/decisions-deterministic%2C%20no%20LLM-5B6573">
</p>

[Try it](#try-it-the-engagement-demo) ·
[Engagement lifecycle](#built-around-the-engagement-lifecycle) ·
[Assurance Suite](#the-assurance-suite) ·
[Why it is defensible](#why-every-number-is-defensible) ·
[How it works](#how-it-works) ·
[Methodology](docs/ASSURANCE_METHODOLOGY.md)

</div>

<br>

![Engagement overview in the Assurance Workspace, on the synthetic engagement demo](docs/assets/assurance-cockpit.png)

Infrastructure projects are approved, financed and audited from bundles of PDF reports, schedules and cost-estimate workbooks. Reviewing one means tying out hundreds of structure rows and thousands of estimate lines by hand. The reviewer must then be able to defend every exception.

**DPR Trace does the tie-out and keeps the record needed to defend it.**

- **Validation engine.** It validates a highway Detailed Project Report (DPR) bundle and cites every result to an exact page, table row, bounding box or workbook cell.
- **Assurance Suite.** It runs the work the way Big 4 audit, assurance, advisory and forensic teams run an engagement: materiality, sampling, forensic analytics, a risk-rated issue register, maker-checker sign-off and a partner archive lock.
- **Deliverables.** It produces what those teams hand over: an Excel workpaper file and a report of factual findings. Both are sealed so that anyone can verify them offline.

> **Every result must be reproducible from cited source evidence and a versioned rule.**
> The system extracts, cross-checks, reconciles and cites. People verify, judge and sign.

| | |
| --- | --- |
| **Built for** | Audit and assurance teams · infrastructure advisory and lenders' technical reviewers · forensic and integrity teams · engagement quality and risk · DPR appraisal officers and the consultants who prepare DPRs |
| **Goes in** | Hash-pinned digital PDFs and XLSX workbooks, described by a source manifest and a scope manifest |
| **Comes out** | Cited PASS / FINDING / NOT_ASSESSED results · reviewer decisions · workpaper `.xlsx` · report of factual findings `.pdf` · review JSON and PDF · sealed proof pack |
| **Never does** | Approve a project, express an audit opinion, or let an LLM decide anything |
| **Status** | Working prototype (v0.3.0), local deployment, with a fully synthetic demo included |

## Try it: the engagement demo

Nothing private is needed. The generator builds a synthetic, engagement-scale project, then validates it:

- 51 structures described in two reports;
- a 1,201-line cost estimate;
- a dozen planted anomalies, listed in `ANSWER_KEY.json`.

Generating and validating the demo takes about two seconds.

```bash
git clone https://github.com/chknaren6/DPR-Trace.git && cd DPR-Trace
python3 -m venv .venv && source .venv/bin/activate && pip install -e .

python scripts/generate_engagement_demo.py --run
cd engagement_demo && PYTHONPATH=../src uvicorn dpr_trace.server:app --port 8000
```

```text
Engagement demo created: …/DPR-Trace/engagement_demo
  BOQ items: 1201 · stated total Rs 5,24,93,30,067.41
  planted: 6 structure defects, 6 estimate anomalies
  run run_4e90…: PASS=1273 | FINDING=16 | NOT_ASSESSED=1 · 16 findings · 3711 evidence · 0.31s
```

Open <http://127.0.0.1:8000/#/engagement> and walk the engagement:

1. **Choose who you are.** Use the identity control at the top right. The demo team is one click away: Asha Rao (preparer), Vikram Shah (reviewer) and Meera Nair (partner).
2. **Plan.** Check materiality and drag the what-if sliders. Review the monetary-unit sample.
3. **Do the fieldwork.** Vouch a few sampled items. Open the forensic analytics and find the contract-splitting cluster.
4. **Review.** Raise a review note as the reviewer, respond as the preparer, then clear it. Sign the sections off in order and dispose of the findings.
5. **Archive.** Sign as partner. The file locks, the report loses its DRAFT watermark, and every later write is refused.

Press <kbd>Ctrl</kbd>+<kbd>K</kbd> anywhere to jump to a view, finding or export.

## Built around the engagement lifecycle

```mermaid
flowchart TB
    subgraph S1["Plan and test"]
        direction LR
        P["Plan<br/>materiality · sample"] --> R["Assess risk<br/>forensics"] --> F["Fieldwork<br/>tie-out · vouching"] --> E["Evaluate<br/>vs materiality"]
    end
    subgraph S2["Conclude and deliver"]
        direction LR
        V["Review<br/>maker-checker"] --> T["Report<br/>deliverables"] --> A["Archive<br/>lock · seal"] -.-> RF["Roll forward<br/>next revision"]
    end
    S1 --> S2
```

| Phase | What the team needs | What DPR Trace provides | Standard |
| --- | --- | --- | --- |
| **Plan** | Thresholds and a sample design that can be defended | Overall, performance and clearly-trivial materiality from the *cited* stated total. A monetary-unit sampling plan that can be re-performed | ISA 320 · ISA 530 |
| **Assess risk** | Where to look first | Benford, approval-threshold avoidance, same-item-different-rate and duplication tests. Rule-to-assertion coverage | ISA 240 · ISA 315 · ISA 520 |
| **Fieldwork** | Complete, cited testing | 100% deterministic tie-out of structures, declared counts and estimate arithmetic. In-workspace vouching of sampled items | ISA 500 · ISA 530 |
| **Evaluate** | Whether the differences matter | Summary of audit differences (factual, judgmental, projected) accumulated against PM and OM. Stringer upper misstatement limit for the sample | ISA 450 · ISA 530 |
| **Review** | Evidence of who did what | Preparer → reviewer sign-off per workpaper section, with segregation of duties enforced on the server. Review notes that block sign-off. Finding dispositions and management responses | ISA 220 · ISQM 1 |
| **Report** | Client-ready deliverables | Workpaper file and report of factual findings, generated from the run | ISRS 4400 |
| **Archive** | A file nobody can quietly change | Partner lock, Merkle content seal, hash-chained governance ledger and an offline verifier | ISA 230 |
| **Roll forward** | What changed in the next revision | Run-to-run comparison: findings resolved, persisting or new, with a clearance rate | — |

Each ISA cited here has a counterpart among the Standards on Auditing (SA) issued by ICAI. The mapping and every formula are in [`docs/ASSURANCE_METHODOLOGY.md`](docs/ASSURANCE_METHODOLOGY.md).

## The Assurance Suite

The validation engine says *which cited values disagree*. The Assurance Suite answers the questions an engagement team asks next:

- *Does it matter?*
- *How much have we tested?*
- *What looks irregular?*
- *Who reviewed what?*
- *Can anyone prove the file was not changed afterwards?*

The engagement shape is agreed-upon procedures with factual findings, so no opinion is expressed. Every figure is computed in integer paise from the persisted run. None is typed by hand or produced by an LLM.

| Capability | What it does |
| --- | --- |
| **Engagement overview** | The file-status stepper with the overall assessment, then eight status cards: validation, materiality, sampling, forensics, assertions, issues, review and integrity. Each card carries a red/amber/green signal dot. Also the risk heatmap, workpaper sign-off by section and the content seal |
| **Materiality and differences** | Overall materiality (OM), performance materiality (PM) and clearly trivial (CT), computed from the cited stated total. Each difference is classified as factual, judgmental or projected, and those above CT accumulate against PM and OM. What-if sliders recompute the thresholds on the server |
| **Monetary-unit sampling** | Poisson reliability factors and AICPA expansion factors. A seeded systematic selection that the same inputs always reproduce, with a top stratum examined in full. A Stringer bound from the recorded vouching |
| **Forensic analytics** | Benford first-digit and first-two-digit tests with a **size-adjusted MAD**, so clean data at N≈1,000 is not flagged. Approval-threshold avoidance with an exact binomial test. Same item at different rates. Number duplication |
| **Issue register** | Every finding becomes an observation. Each is rated High/Medium/Low by impact × pervasiveness, mapped to assertions, and carries a recommendation, a disposition and a management response (owner, target date) |
| **Review and sign-off** | Each section is signed by a preparer and then by a *different* reviewer. An open review note blocks review, and only the person who raised a note can clear it. The partner can sign only a complete file, which then **locks**: every later write gets HTTP 409 |
| **Sealed, chained file** | An RFC 6962-style Merkle root over every run record, with per-record inclusion proofs. An append-only governance ledger anchored to that root; SQLite triggers refuse `UPDATE` and `DELETE` |
| **Roll-forward** | Findings are matched across DPR revisions by their location, not by their text |

### What it finds in the demo

| Area | Result |
| --- | --- |
| **Validation** | 1,290 results over 3,711 cited evidence records in 0.3 s: `PASS=1273 · FINDING=16 · NOT_ASSESSED=1`. The one not-assessed item is the absent officer checklist, reported as a coverage gap |
| **Materiality** | OM ₹10.50 Cr (2% of the cited ₹524.93 Cr stated total) · PM ₹7.87 Cr · CT ₹52.5 L. Differences reach **108.7% of PM**: a ₹4.51 Cr arithmetic overstatement, a ₹93.3 L understatement and a ₹3.12 Cr duplicated line. Four trivial differences (₹0.40 to ₹1,868) are listed but not accumulated |
| **Sampling** | 90% confidence, n = 181, interval ₹2.90 Cr. This selects 167 distinct items, 62 of them in the top stratum, covering 72.7% of book value. The selection seed includes the run id, so these counts vary slightly from run to run |
| **Forensics** | **16 amounts just below the ₹5 lakh approval limit against 4 just above (p = 0.006)**: the planted contract-splitting cluster. Fe500D reinforcement priced 31.7% above identical lines. ₹4,99,500 repeated four times. Benford correctly reports conformity: the raw first-digit MAD of 0.0071 would read as "acceptable", but the excess over chance is only 0.0003 |
| **Issue register** | 3 High · 6 Medium · 7 Low. The High observations are the unmatched major-bridge rows, rated systemic |
| **Integrity** | 5,021 records sealed. Changing a single character of a single evidence value makes the offline verifier fail |

<table>
<tr>
<td width="50%"><img src="docs/assets/assurance-materiality.png" alt="Materiality and summary of audit differences with what-if sliders"><br><sub><b>Materiality and differences</b>: thresholds from the cited total, with live what-if</sub></td>
<td width="50%"><img src="docs/assets/assurance-forensics.png" alt="Forensic data analytics: Benford, threshold avoidance, rates, duplicates"><br><sub><b>Forensic analytics</b>: Benford, approval-threshold avoidance, rates, duplicates</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/assets/assurance-sampling.png" alt="Monetary-unit sampling with in-line vouching"><br><sub><b>Monetary-unit sampling</b>: seeded selection with in-line vouching</sub></td>
<td width="50%"><img src="docs/assets/assurance-signoff.png" alt="Review, sign-off, notes and hash-chained ledger"><br><sub><b>Review and sign-off</b>: maker-checker, notes, ledger and inclusion proofs</sub></td>
</tr>
</table>

### Deliverables

![Report of factual findings: cover, observations, and materiality / sampling / forensics pages](docs/assets/factual-findings-report.png)

| Deliverable | Contents |
| --- | --- |
| **Workpaper file** (`.xlsx`) | Ten sheets: cover with seal, lead schedule with sign-offs, issue register, materiality and SAD, MUS sample with vouching columns, forensics, assertion matrix, evidence index, full ledger, tick-mark legend. Indian lakh/crore number formats |
| **Report of factual findings** (`.pdf`) | Purpose and restriction on use; procedures and factual results by workpaper section; heatmap and observations with management responses; materiality and SAD; sampling; forensic indicators; integrity appendix; sign-off. Watermarked DRAFT until the partner signs |
| **Sealed proof pack** (`.zip`) | Review package, run statistics, `seal.json`, `ledger.json`, `assurance.json` and `VERIFY.md`, which together let anyone re-verify the file |
| **Review package** (`.json` / `.pdf`) | Schema-validated results, findings, evidence and decisions ([`schemas/review_package_v1.json`](schemas/review_package_v1.json)) |

All four can be downloaded from the workspace's Deliverables page. The first two are also written by the command line: `validate_run.py --assurance`.

## Why every number is defensible

1. **Cited or silent.** Before any comparison, a citation gate checks the source bytes, evidence hashes, page ranges, bounding boxes and raw values. Evidence that fails produces `NOT_ASSESSED`, never a guessed finding.
2. **Deterministic.** The same sources, scope and rule versions always give the same results. The sample is seeded, so a reviewer can re-perform the selection.
3. **Exact money.** All amounts are integer paise, so totals, materiality and sampling have no floating-point drift.
4. **Abstains rather than invents.** If there is no cited benchmark, materiality is `NOT_ASSESSABLE`. If there are too few amounts, Benford is not run. An absent checklist is disclosed as a coverage gap.
5. **No LLM in the decision path.** Optional narration only rephrases computed results, and an evidence verifier strips any claim that is not in the run.
6. **Tamper-evident.** Every run record is sealed into a Merkle root, and every governance action is chained to it. The verifier recomputes everything and trusts nothing stated inside the pack:

```text
$ python scripts/verify_seal.py dpr-trace-proof-run_cb47….zip --record finding_62a0…
Run            run_cb478d89e6174e06b62d65e3635fbe3b
Records        5021 (evidence 3711, result 1290, finding 16, run 1, source 3)
Computed root  dc4043dfbb3247bab2700d06442b04f2587143036527b6a21b328a55e57fb02d
Stated root    dc4043dfbb3247bab2700d06442b04f2587143036527b6a21b328a55e57fb02d  [PASS]
Ledger         26/26 entries  [PASS]
Ledger head    eca4ae6b2f38c278cf4716b147b7830d4f24616181027a541ff43487bd9fb5c3
Inclusion      finding finding_62a0098d4be94bb588305c20174b94f3 — 13 sibling hashes  [PASS]
VERIFIED
```

Rewrite who signed one ledger entry and the same command exits with status 1:

```text
Ledger         7/26 entries — ENTRY_TAMPERED — stored content no longer matches its hash at seq 8  [FAIL]
VERIFICATION FAILED
```

Editing one character of one evidence value fails the same way, at the seal: `Stated root … [FAIL]`.

## How it works

```mermaid
flowchart TB
    subgraph EV["1 · Evidence"]
        direction LR
        IN["PDF reports, schedules<br/>and cost workbook"] --> MAN["Source manifest<br/>SHA-256 · role · pages"] --> EXT["Extraction adapters<br/>page · row · bbox · cell"] --> LED[("Evidence ledger<br/>SQLite + FTS5")]
    end
    subgraph VA["2 · Validation"]
        direction LR
        RUL["Deterministic rules<br/>scope manifest + versioned packs"] --> GATE{"Citation<br/>gate"}
        GATE -->|cited| OUT["PASS / FINDING"]
        GATE -->|not citable| NA["NOT_ASSESSED"]
    end
    subgraph AS["3 · Assurance"]
        direction LR
        REV["Officer review<br/>deviation groups"] --> SUITE["Assurance Suite<br/>materiality · MUS · forensics<br/>register · sign-off"] --> SEAL["Merkle seal and<br/>chained ledger"] --> DEL["Workpaper · report<br/>proof pack"]
    end
    EV --> VA --> AS
```

<details>
<summary><b>The eight design decisions behind the pipeline</b></summary>

1. **Source versions are pinned before review.** Every source is declared in [`data/manifest.json`](data/manifest.json) with its role, filename, SHA-256 hash and page count. Files that do not match the configured bytes are rejected before extraction, so a review cannot silently mix revisions.
2. **Extraction produces evidence, not just text.** PDF adapters record the following for each extracted value:
   - raw value and normalized value;
   - page, table, row and bounding box;
   - extraction method and quality reason.

   The workbook adapter records worksheet, cell, displayed value, formula context and normalized number. The workspace uses this provenance to show the exact source crop or cell trail behind each result.
3. **Scope is configuration, not hidden code.** [`config/scope_manifest.yaml`](config/scope_manifest.yaml) declares:
   - source roles;
   - table anchors and page ranges;
   - which tables may be compared;
   - declared-count groups and workbook scope;
   - specification checks;
   - which checks must report a coverage gap when their inputs are absent.

   A comparable new project is often a configuration change, not a rewrite.
4. **Rules are deterministic and versioned.** The rule packs in [`config/rules`](config/rules) define comparison behaviour, rounding, severity policy and materiality thresholds. Each result is one of:
   - **PASS**: the cited evidence satisfies the rule;
   - **FINDING**: the rule confirms a discrepancy and links its evidence;
   - **NOT_ASSESSED**: the inputs are insufficient, so the system abstains.
5. **A citation gate runs before any comparison is trusted.** Source bytes, evidence hashes, page ranges, bounding boxes and raw values are verified first. A failure produces `NOT_ASSESSED`, never a speculative finding.
6. **Identity matching is deliberately conservative.** The field being tested is excluded from the identity basis. Unique signatures can confirm a pair; repeated ones pair only as sequence candidates. Rows with no counterpart become completeness findings. When two sources disagree, both cited values are shown and the reviewer decides which governs.
7. **Findings become a decision workflow.** Each finding carries:
   - its impact type and severity;
   - a drafted observation grounded in evidence, with ungrounded parts marked for officer input;
   - a suggested action;
   - append-only decisions.

   **Deviation Intelligence** groups related findings into systemic patterns, so the correction that clears the most errors can be done first.
8. **LLMs are assistive, never authoritative.** Narration is filtered against an evidence allowlist. Invented chainages, IDs, counts or verdict language are removed before display. The interface always discloses the provider and whether the text came from an LLM or the deterministic fallback.

</details>

### Validation rules

| Rule | Check | Identity / evidence basis |
| --- | --- | --- |
| R-CH-01 | Chainage parity between report and schedule rows | Structure type + span; the tested chainage is excluded |
| R-ST-01 | Span-arrangement parity | Structure type + chainage |
| R-PR-01 | Presence parity: the record exists in both documents | Structure type + chainage |
| R-CNT-01 | Declared totals against each other and against detail-row counts | Citation-verified summary-table lines |
| R-COV-01 | Table coverage, row-sequence continuity, declared-nil verification | Per configured table |
| R-BOQ-01 / R-BOQ-02 | Quantity × rate recalculation, stated-total recomputation, duplicate item signatures | Worksheet cells; integer-paise arithmetic |
| R-CODE-01 | Specification compliance for codified parameter limits | Anchored parameter + clause citation |
| R-TXT-01 | Text-layer readability gate | Per document; scanned pages are reported, not skipped |

R-CODE-01 covers only the clauses codified in [`config/rules/r-code-01.yaml`](config/rules/r-code-01.yaml). It is not a complete engineering-code corpus.

## Interfaces

### Assurance Workspace (web)

[`dpr_trace.server`](src/dpr_trace/server.py) serves the Assurance Workspace: dependency-free HTML and JavaScript modules, with no frontend build step. It is laid out like an audit-firm engagement tool:

- A product bar showing the client and engagement ID, global search (<kbd>Ctrl K</kbd>) and the signed-in team member.
- Navigation grouped by engagement phase, with workpaper references (WP-F/G/H) and live counts of findings awaiting disposition and open review notes.
- A context bar that shows the file status and whether the governance ledger verifies. Every page carries it.
- Workpaper pages open with a sign-off strip: prepared by, reviewed by, open notes and the reference standard.
- Status uses one visual language: a small signal dot with a legend (Action required, Attention, On track). Coloured borders and tinted panels are not used. Numbers stay in ink, and colour appears only on the dot, the chart or the heatmap cell.
- No internal code is shown raw. Enums, rule IDs and amounts are rendered as plain language and ₹ with Indian digit grouping.

| Phase | Views |
| --- | --- |
| **Overview** | Engagement overview · validation summary with results by check and run details |
| **Planning** | Materiality and summary of differences (WP-F) · audit sampling with in-line vouching (WP-G) |
| **Fieldwork** | Findings review with side-by-side cited evidence and recorded dispositions · evidence explorer with FTS5 search · forensic analytics (WP-H) · deviation analysis · drawing triage |
| **Completion** | Issue register with heatmap filtering and management responses · review and sign-off with notes, ledger timeline and inclusion proofs · roll-forward |
| **Reporting** | Deliverables: workpaper, report of factual findings, sealed proof pack, review JSON and PDF, portfolio |
| **Tools** | Hash-verified upload-to-run · citation-first question answering · methodology and data reference |

A legacy Streamlit workbench ([`src/dpr_trace/app.py`](src/dpr_trace/app.py)) shares the same engine, storage and exports.

### Command line

| Script | Purpose |
| --- | --- |
| [`generate_engagement_demo.py`](scripts/generate_engagement_demo.py) | Build (and with `--run`, validate) the synthetic engagement project and its answer key |
| [`validate_run.py`](scripts/validate_run.py) | Validate a project; `--assurance` also writes the workpaper, factual-findings report, seal and assurance view |
| [`verify_seal.py`](scripts/verify_seal.py) | Verify a proof pack or a stored run offline: seal, ledger chain and `--record` inclusion proofs. Exits 0 or 1 |
| [`batch_validate.py`](scripts/batch_validate.py) | Validate many project folders and write `portfolio_summary.json` |
| [`propose_manifest.py`](scripts/propose_manifest.py) | Draft scope-manifest entries from a new PDF's table captions, for human review |
| [`seeded_defect_eval.py`](scripts/seeded_defect_eval.py) | Adversarial evaluation over generated projects with planted defects |
| [`benchmark_pipeline.py`](scripts/benchmark_pipeline.py) · [`print_run_stats.py`](scripts/print_run_stats.py) | Throughput benchmark · reprint persisted run figures |

<details>
<summary><b>HTTP API</b></summary>

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/runs` · `/api/runs/{id}/package` · `/stats` · `/reconciliation` · `/deviation` | Runs and their persisted results |
| GET | `/api/runs/{id}/evidence/search` · `/evidence/{eid}/crop` · `/evidence/{eid}/page` | Evidence search and cited source crops |
| POST | `/api/runs/{id}/findings/{fid}/decision` | Record a finding disposition (409 once archived) |
| GET | `/api/runs/{id}/assurance` | Whole engagement view: tiles, materiality, SAD, sampling, forensics, assertions, register, state, seal, chain |
| GET | `/api/runs/{id}/assurance/sampling?confidence=&tolerable_inr=&expected_pct=&seed=` | Re-plan MUS with overrides (exploration only) |
| GET | `/api/runs/{id}/assurance/what-if?overall_pct=&performance_pct=` | Materiality sensitivity |
| GET | `/api/runs/{id}/ledger` · `/ledger/verify` | Ledger events; re-derive the seal and replay the chain from storage |
| GET | `/api/runs/{id}/seal` · `/seal/proof/{record_id}` | Merkle root; inclusion proof for one record |
| POST | `/api/runs/{id}/assurance/signoff` · `/notes` · `/notes/{nid}/respond` · `/notes/{nid}/clear` | Maker-checker workflow (422 on a rule violation, 409 once archived) |
| POST | `/api/runs/{id}/assurance/mgmt-response` · `/assurance/vouch` | Management responses; vouching results |
| GET | `/api/compare?base=&target=` | Roll-forward between two runs |
| GET | `/api/runs/{id}/export/workpaper.xlsx` · `/export/report.pdf` · `/proof.zip` · `/export.json` · `/export.pdf` | Deliverables |

Every governance POST needs an `actor`, which is recorded in the ledger.

</details>

## Quick start

**Prerequisites:** Python 3.12. Tesseract OCR is optional, for the experimental drawing-crop OCR; without it that path visibly abstains. Docker is needed only for the container deployment.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip && pip install -e .
```

**Option A: engagement demo (recommended).** See [Try it](#try-it-the-engagement-demo) above.

<details>
<summary>Produce the same deliverables headlessly</summary>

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

`--assurance` writes `workpaper.xlsx`, `factual_findings.pdf`, `seal.json` and `assurance.json` next to the review package. Verify a proof pack downloaded from the workspace with:

```bash
python scripts/verify_seal.py dpr-trace-proof-<run_id>.zip --record <finding_id>
```

</details>

<details>
<summary><b>Option B: minimal synthetic demo</b></summary>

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
cd synthetic_demo && PYTHONPATH=../src uvicorn dpr_trace.server:app --port 8000
```

The expected CLI output is `PASS=4 | FINDING=3 | NOT_ASSESSED=2`: seven real checks plus two separately reported coverage gaps. For the legacy interface, run `PYTHONPATH=../src streamlit run ../src/dpr_trace/app.py` from the same folder.

</details>

<details>
<summary><b>Option C: NH-753B reference sample (authorized archive only)</b></summary>

The sample archive is intentionally excluded from Git.

```bash
python scripts/prepare_sample.py "/path/to/downloaded-sample.zip" --include-inventory
python scripts/validate_run.py \
  --input-dir sample_data/private \
  --boq-file "sample_data/private/Cost Estimate - Road works (R4) (15.09.2026).xlsx"
uvicorn dpr_trace.server:app --port 8000
```

`prepare_sample.py` extracts only hash-listed files and stops on a hash mismatch. `validate_run.py` persists the SQLite ledger and writes `runs/<run_id>/review_package.json` and `review_package.pdf`.

</details>

## Configuration

Set `DPR_TRACE_PROJECT=/path/to/project` to point either interface at a project directory containing `data/` and `config/`. Copy [`.env.example`](.env.example) to `.env` for local settings. Real environment variables take precedence, and everything is optional: without an LLM key, validation and deterministic narration still run.

| Variable | Purpose |
| --- | --- |
| `DPR_TRACE_PROJECT` | Project directory containing `data/` and `config/` (default: the current directory) |
| `DPR_TRACE_DATA` | Override for the manifest directory inside the project |
| `LLM_PROVIDER` | `deterministic`, `gemini`, `openai`, `ollama` or auto-selection |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | Gemini narration through the OpenAI-compatible endpoint |
| `OPENAI_API_KEY` / `LLM_MODEL` | OpenAI narration |
| `OLLAMA_HOST` / `OLLAMA_MODEL` | Local Ollama narration, no API key |
| `DPR_TRACE_TESSERACT_CMD` | Path to a Tesseract binary that is not on `PATH` |

An optional `config/engagement.yaml` sets the engagement methodology. Without it, the defaults documented in [`assurance/engagement.py`](src/dpr_trace/assurance/engagement.py) apply. The demo writes this one:

<details>
<summary><code>config/engagement.yaml</code></summary>

```yaml
engagement:
  engagement_id: ENG-2026-SYN-014
  client: Synthetic Highway Authority — Package 3 (generated demo)
  engagement_type: Machine-assisted agreed-upon procedures over a Detailed Project Report (ISRS 4400 analogue)
  currency: INR
  team:
  - {name: Asha Rao, role: Preparer — Senior Associate}
  - {name: Vikram Shah, role: Reviewer — Manager}
  - {name: Meera Nair, role: Engagement Partner}
materiality:
  benchmark: auto                 # cited stated total → item population → configured amount
  overall_pct: '2.0'
  performance_pct: '75'
  clearly_trivial_pct: '5'
  rationale: 'Estimate review, moderate inherent risk: 2% of the stated project cost; PM at 75% ...'
sampling:
  confidence: '0.90'
  tolerable_misstatement: performance_materiality
  expected_misstatement_pct_of_tm: '10'
forensics:
  approval_thresholds_inr: [500000, 1000000, 2500000, 10000000]
  threshold_band_pct: '5'
  ssd_rate_deviation_pct: '15'
```

</details>

## Evidence of quality

| Measure | Result |
| --- | --- |
| **Test suite** | 104 tests, 27 of them end-to-end Assurance Suite tests against a freshly generated engagement demo |
| **Adversarial evaluation** | 150 generated projects (120 with planted defects, 30 clean) run through the production engine. **208/208 planted defects detected** across 9 defect types; **0 false findings** over 590 clean checks; about 37 ms per project ([report](evaluation/seeded_defect_report.md)) |
| **Benchmark** | The real 138-page, 9.5 MB package validates in **9.7 s** on one CPU, about 14.3 pages/s ([report](evaluation/benchmark_report.md)) |
| **Reference sample** | NH-753B: 150 real checks plus 1 coverage gap. 138 PASS · 12 findings over 322 evidence records, 22 tables and 249 structure rows |
| **Hand-checked control** | 28 chainage fields + 51 BOQ cells: 79/79 correct |

```bash
PYTHONPATH=src python -m unittest discover -s tests -v   # 104 tests
python scripts/seeded_defect_eval.py                      # adversarial evaluation
```

<details>
<summary><b>What the tests cover, and what the reference sample found</b></summary>

`tests/test_assurance.py` covers:

- Poisson factors against the AICPA tables, the sample-size formula, selection reproducibility and seed sensitivity, and Stringer bounds;
- χ² and binomial tails, and every planted forensic signal;
- integer-paise materiality and SAD classification;
- Merkle determinism and inclusion proofs;
- chain tamper detection (`GENESIS_MISMATCH`, `BROKEN_LINK`, `ENTRY_TAMPERED`) and the SQLite append-only triggers;
- every segregation-of-duties and partner-gate rule, and the archive lock across the API;
- offline verification of an exported proof pack, before and after tampering;
- graceful abstention on runs without an estimate and on 100%-examination plans.

Tests that need the private sample package skip cleanly when it is not present.

The **NH-753B reference run** found real properties of the documents:

- 5 minor intersections in Schedule B §3.1.2 absent from Main Report Table 6-15 (Major, record completeness);
- 4 declared-count conflicts between Main Report Table 6-8 and Schedule B §7.7, including an 11-PUP declaration that contradicts the same report's 12 detail rows (Major);
- 2 chainage candidate conflicts with 5 m deltas, held as `PENDING_OFFICER_ASSESSMENT`;
- 1 stated BOQ total off by ₹0.02 from the recomputed item sum (Minor under the cap in [`r-boq-02.yaml`](config/rules/r-boq-02.yaml)).

The coverage gap is R-COMP-01: no officer completeness checklist exists in the sources. All figures come from `stats.run_stats()`; [`print_run_stats.py`](scripts/print_run_stats.py) reprints them. The sample documents and the hand-checked golden files are not committed, in line with the source-material use restriction.

</details>

## Beyond highways

The reusable idea is broader than roads: **pin the evidence, declare what may be compared, run deterministic checks, cite every result and keep the human decision visible.** The `dpr_trace.assurance` layer works on any run with a monetary population. It provides materiality, sampling, forensics, the issue register, sign-off, the seal and the deliverables.

| Setting | Natural checks |
| --- | --- |
| **Audit and assurance** | Tie client schedules to contracts and ledgers, test evidence packs, sample and vouch, and keep reviewer disposition and sign-off on a sealed file |
| **Lenders' and independent engineers** | Independent DPR and estimate reviews for lenders, authorities and PPP sponsors, with materiality, sampling and a factual-findings report |
| **Forensic and integrity** | Contract splitting under approval limits, rate inflation, duplicated lines, all tied to cited cells |
| **Finance operations** | Invoice ↔ PO ↔ receipt ↔ payment reconciliation: presence parity, duplicates, amount recomputation, total breaks |
| **Procurement and grants** | Bids, contracts, pricing schedules and deliverable lists before award or payment |
| **Regulated reporting** | Figures and disclosures consistent across forms, annexes and workbooks, with explicit `NOT_ASSESSED` states |

<details>
<summary><b>What carries over, and what an adaptation needs</b></summary>

**What carries over directly:**

- hash-pinned source inventories and provenance-first extraction;
- deterministic PASS / FINDING / NOT_ASSESSED outcomes and conservative identity matching;
- scope-relative absence checks and integer minor-unit money;
- versioned rules and severity policy, and append-only decisions;
- the whole Assurance Suite;
- schema-validated exports and verified, optional LLM narration;
- defect-seeding evaluation.

**What an adaptation needs:**

1. a source manifest for the new bundle;
2. a scope manifest naming the tables, anchors, worksheets and comparison groups;
3. domain rules for tolerances, comparators, materiality and severity, which may mean new rule modules;
4. extraction adapters for new input types such as scanned forms, CSV or API data, Word, or CAD/GIS;
5. reviewer vocabulary and an assertion map that fit the firm's methodology, and firm parameters in `engagement.yaml`;
6. SSO-bound identity, secure deployment and integration with existing workpaper systems;
7. a hand-checked control set and seeded-defect evaluation before anyone relies on the result.

**Poor fit:** tasks that need unrestricted semantic interpretation, judgement on legal or accounting sufficiency, extraction from mostly unanchored free text, or automated final approval.

</details>

## Repository map

<details>
<summary>Show the layout</summary>

```text
config/
  scope_manifest.yaml       project scope, anchors, comparisons and coverage declarations
  rules/                    versioned rule packs and severity policy
  engagement.yaml           (optional, per project) engagement methodology parameters
data/manifest.json          hash-pinned source inventory
docs/
  ASSURANCE_METHODOLOGY.md  ISA-aligned materiality, MUS, forensics, sign-off and seal design
  CONCEPT_NOTE.md           concise problem/solution note
  TECHNICAL_DOC.md          architecture and verification notes
  assets/                   README screenshots
evaluation/                 adversarial evaluation and benchmark reports
schemas/                    review-package JSON Schema
scripts/                    demo, validation, verification, onboarding, evaluation, benchmark
src/dpr_trace/
  assurance/                seal, materiality, sampling, forensics, assertions, workflow,
                            roll-forward, cockpit, workpaper, report
  adapters/ extractors/     PDF, workbook and drawing input
  rules/                    deterministic check implementations
  llm/                      provider selection, narration and evidence verifier
  web/                      Assurance Workspace assets served by FastAPI
  validation.py             validation orchestration
  storage.py                SQLite ledger, review events, governance chain, search
  deviation.py              finding grouping and fix previews
  export.py                 JSON, PDF and proof-pack serialization
tests/                      unit and end-to-end regression tests
```

</details>

## Docker

```bash
docker compose up --build
```

The workspace is served at <http://127.0.0.1:8000>, and SQLite state persists in a named volume. The container runs with a read-only root filesystem, dropped capabilities and no-new-privileges. It is a local evaluation deployment, not a hardened multi-tenant service.

## Limits and boundaries

- **People stay accountable.** The system drafts observations and organizes evidence. It does not approve, reject or certify a project.
- **No opinion, no assurance conclusion.** Materiality indicators, sampling conclusions and forensic signals inform the engagement team. Whether the estimate is materially misstated, whether a signal is irregular, and whether the sample supports reliance are decisions for the team and the partner.
- **Identity is self-declared in the prototype.** A deployment must bind identity and roles to firm SSO before segregation of duties means anything.
- **The ledger is tamper-evident, not tamper-proof.** Someone with database access could rewrite the whole chain. They could not do so without changing the head hash recorded in any earlier proof pack, so keep exported packs outside the system.
- **Sampling evaluates; it does not vouch.** MUS bounds the differences the team records against measurement books and schedules of rates. The suite does not read those documents.
- **Coverage is explicit and partial.** The reference bundle has no completeness checklist, so R-COMP-01 reports a coverage gap. Specification checks cover only codified clauses.
- **Absence proofs are scope-relative.** They mean "not found in the configured anchored segments".
- **Digital text layers matter.** Scanned pages are detected and reported; OCR is optional and assistive.
- **Assistive features are limited.** Clause retrieval is keyword-based, and drawing triage detects regions but does not read drawings.
- **No live integrations, local deployment only.** There is no production integration with government systems, ERPs, document management or workpaper systems.
- **No autonomous decisions.** LLMs, embeddings, copilots and detection aids cannot confirm identity, set severity, choose governing values or alter outcomes.

---

**Further reading:**

- [Assurance methodology](docs/ASSURANCE_METHODOLOGY.md)
- [Technical documentation](docs/TECHNICAL_DOC.md)
- [Concept note](docs/CONCEPT_NOTE.md)

All demo data is synthetic and generated by the scripts in this repository. The private sample documents are not committed.
