# DPR-Trace — Technical Documentation (submission draft)

## Architecture

```
PDFs/XLSX ──► extractors (pdfplumber/PyMuPDF, openpyxl)
                │  page + bbox + raw-value provenance per record
                ▼
          Evidence ledger (SQLite, append-only, FTS5 search)
                │
                ▼
          run_configured_validation()
                │  scope_manifest.yaml: which tables/cells compare
                │  config/rules/*.yaml: versioned rule packs
                ▼
          check_results ──► stats.run_stats()  ◄── single source of truth
                │                for every count in UI/docs
                ├──► reconciliation (evidence → rows → checks funnel)
                ├──► deviation.analyze_deviation() (grouping, priorities,
                │    internal contradictions, fix previews)
                ├──► llm.agent + verifier (optional narration)
                ├──► assurance.build_assurance() — engagement layer:
                │    materiality/SAD (ISA 320/450), MUS (ISA 530),
                │    forensics (ISA 240/520), assertions + issue register,
                │    maker-checker workflow (ISA 220), Merkle seal +
                │    hash-chained governance ledger (ISA 230)
                └──► exporters (review_package.json/.pdf, sealed proof-pack
                     ZIP, workpaper .xlsx, factual-findings .pdf)
```

The Assurance Suite is specified in
[`ASSURANCE_METHODOLOGY.md`](ASSURANCE_METHODOLOGY.md). It never alters a
check outcome. It reads the persisted run plus the governance ledger, and
it writes only append-only `governance_event` rows. Those rows are
hash-chained from a genesis bound to the run's Merkle content seal, and
SQLite triggers refuse UPDATE and DELETE on them.

Two interfaces over the same engine: the **web console**
(`dpr_trace.server` — FastAPI + dependency-free HTML/JS, views for
dashboard/findings board, officer review, evidence explorer with cited
crops, deviation intelligence, drawing scan, copilot, export, new-run
upload, and a separate Methodology & data screen carrying pipeline,
rule catalog, coverage, run analytics, reconciliation and provenance)
and the legacy **Streamlit workbench** (8 tabs): Overview, Explore
evidence, Deviation Intelligence, Drawing scan, Copilot, Officer
review, Export package,
Portfolio. Officer decisions persist as append-only review events.

## Rule engine

- `scope_manifest.yaml` declares comparison groups (which table in which
  source compares to which), segment anchors and column roles — nothing
  document-specific lives in code.
- `config/rules/*.yaml` — one versioned pack per check family
  (R-CH-01 chainage, R-ST-01 span, R-PR-01 presence, R-CNT-01 counts,
  R-COV-01 coverage, R-BOQ-01 row arithmetic, R-BOQ-02 stated totals,
  R-CODE-01 codified spec clauses, R-TXT-01 text-layer readability).
- Check outcomes: PASS / FINDING / NOT_ASSESSED (citation-gate failure —
  never a guessed result). Findings typed Major/Minor/Advisory/
  PENDING_OFFICER_ASSESSMENT per the versioned severity policy.

## Coverage gaps (honest accounting)

Checks whose inputs don't exist in the sources produce results marked
`not_assessed_reason` — currently only R-COMP-01 (no officer checklist).
`run_stats()` reports them as **coverage gaps, separate from real
checks**: 150 real + 1 gap = 151 results.

## Money model (`money.py`)

- Integer paise only; `to_paise` rejects float input.
- `multiply_to_paise(quantity, rate)` — Decimal product, ROUND_HALF_UP.
- `half_unit_paise(decimals)` — Decimal half-unit bound (avoids the
  `round(0.5)=0` banker-rounding hole).
- `format_inr` — Indian digit grouping (Rs 1,23,456.78).
- Thresholds (`materiality_cap_paise`, rounding policy) live in
  `r-boq-01/02.yaml`, loaded at runtime — no money literals in `src/`.

## Deviation Intelligence (`deviation.py`)

Deterministic grouping keys (`present_absent:<table>`,
`declared_count`, `chainage_delta:<Xm>`, `boq_stated_total`), priority
P1/P2/P3, executive brief computed from the same `run_stats()` numbers.
Internal-contradiction detection: a declared total that disagrees with
the same document's `detail_counts_by_role` (computed, not keyed to any
structure type). Fix previews show both governing options — the tool
never picks one.

## LLM layer (`llm/`)

```
computed results (deviation groups / retrieved chunks / fix options)
        │  prompts built in code; retrieval + numbers stay deterministic
        ▼
providers.get_provider() ──► complete(prompt)  (temperature = 0.0)
        │                        │  gemini | openai | ollama | deterministic
        │                        ▼  any failure → deterministic + set_llm_error(reason)
        ▼
llm.narrator ──► verifier.sanitize_narration(text, evidence allowlist)
        │         invented chainage / finding ID / table / count → sentence removed
        │         verdict or governing-value language → "Officer to decide" sentinel
        ▼
UI: verified text + badge (provider · model · blocked-claim count)
    raw output kept for the Verified/Raw toggle and the Test-LLM panel
```

- Providers: `deterministic` (default), `gemini`, `openai`, `ollama`.
  Gemini rides Google's OpenAI-compatible endpoint. Selection:
  `LLM_PROVIDER` env, else auto (GEMINI_API_KEY → OPENAI_API_KEY →
  deterministic). `get_provider()` never raises; `env.llm_status()`
  feeds the sidebar card (provider, model, key present, mode, reason).
- Three narrated surfaces, all behind the same gate: executive brief
  (`narrate_deviation_brief`), copilot answers (`answer_question` —
  retrieval is deterministic and citations are returned from the
  retrieved chunks, never parsed from generated text) and fix-preview
  narration (`narrate_fix_preview` — both options described, never a
  pick). `DeviationAgent` remains read-only over the run package.
- `verifier.sanitize_narration` filters per sentence against an
  allowlist built from run evidence: invented chainages, finding IDs,
  table references and counts are removed; outcome/governing language is
  replaced by the officer-decides sentinel; every output carries a
  `Verified against evidence · Blocked claims: N` footer.
- The binary `verify_narration` (package + scope scoped) still gates
  the agent's verdict/brief drafts end to end.
- Badges always disclose who wrote the text; provider init or API
  failure falls back to deterministic narration with the reason shown —
  no LLM output is ever stored as a result, finding or verdict.

## Evidence & reproducibility

- Every Evidence row carries source bytes hash, page, bbox, raw value.
- Per-phase pipeline profile persisted per run.
- `scripts/print_run_stats.py` reprints the frozen numbers table from
  the persisted package; `scripts/propose_manifest.py` drafts
  scope-manifest entries for a new DPR; `scripts/batch_validate.py`
  produces `portfolio_summary.json` across projects.
- Export tab → sealed proof pack ZIP, containing:
  - review_package.json, run_stats.json and counts.md;
  - seal.json, ledger.json, assurance.json and VERIFY.md.

  `scripts/verify_seal.py` recomputes the Merkle root from the package,
  replays the ledger from its seal-anchored genesis, and checks per-record
  inclusion proofs offline.

## Deployment

- Local: `streamlit run src/dpr_trace/app.py` (+ `.env` for keys —
  gitignored, real env vars win).
- Docker: `docker compose up --build` — non-root, read-only rootfs,
  no-new-privileges, cap_drop ALL, state in a named volume. `.env` is
  in `.dockerignore` (never baked); compose passes it via `env_file`
  (optional). Dockerfile copies only src/config/schemas/manifest —
  sample PDFs, runs and golden sets cannot enter the image.

## Verification

- 104 unit tests (`PYTHONPATH=src python -m unittest discover -s tests`):
  the 27 in `test_assurance.py` cover MUS factors, selection and bounds;
  χ²/binomial tails and the forensic signals; materiality and SAD; seal
  and inclusion proofs; chain tamper codes and append-only triggers;
  segregation of duties, the partner gate and the archive lock (incl.
  HTTP 409); and offline proof-pack verification. The remaining tests cover:
  money paise, run_stats, reconciliation sums, deviation grouping +
  internal-conflict + fix-preview, verifier fabrication rejection,
  provider selection/fallback, LLM surfaces (sanitize gate, narrator
  fallback, citations-from-evidence), spec-compliance + readability
  checks, synthetic end-to-end pipeline + UI.
- Adversarial evaluation (`scripts/seeded_defect_eval.py` →
  `evaluation/seeded_defect_report.md`): 150 generated project variants
  run end-to-end through the production engine — **100% seeded-defect
  recall (208/208, 9 defect types incl. spec violations and scanned
  pages), 100% clean-variant precision (0 false findings / 590
  checks)**, ~37 ms per variant.
- Benchmark (`scripts/benchmark_pipeline.py` →
  `evaluation/benchmark_report.md`): the real 138-page / 9.5 MB package
  validates in 9.7 s mean on one CPU (14.3 pages/s); BOQ streaming
  (read_only openpyxl) cut the workbook phase 21.0 s → 6.7 s.
- ruff clean; hardcoding greps (chainages, table IDs, structure codes,
  money literals) return zero hits in `src/` (enforced by a unit test
  that scans `src/` + `scripts/`).
- Hand-checked control: 28 chainage fields + 51 BOQ cells = 79/79.
  Remaining outputs share the deterministic path but are not
  individually hand-verified.
