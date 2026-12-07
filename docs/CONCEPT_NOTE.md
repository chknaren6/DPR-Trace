# DPR-Trace — Concept Note (submission draft)

Evidence-linked validation workbench for highway DPR appraisal.
Key figures below are from `run_stats()` on run
`run_cade5bd0074743e68cc0e48856b9aae6` — regenerate with
`PYTHONPATH=src python scripts/print_run_stats.py` before upload.

## Problem

DPR appraisal officers cross-check hundreds of records across the Main
Report, Schedule B and the cost workbook by hand. Errors hide in three
places: records absent from summary tables, declared totals that
disagree with the same document's own detail rows, and arithmetic that
drifts by paise. Manual review is slow and unauditable — a finding
without a cited page and bbox cannot be defended.

## Approach

**Every result must be reproducible from cited source evidence and a
versioned rule.** The deterministic pipeline extracts tables and
workbook cells with page/bbox provenance, compares them under
config-driven scope and rule manifests, and writes each check result
with its evidence trail. An officer reviews findings, never raw output.

Assistive layers read run data but cannot alter outcomes:

- **Deviation Intelligence** groups 12 findings into 3 systemic patterns
  covering 11 — "fix Schedule B first" instead of 12 disconnected rows.
- **LLM narration** (Gemini / OpenAI / Ollama / deterministic fallback)
  only rephrases computed results. An evidence verifier rejects any
  narrated claim — chainage, finding ID, table, count — not present in
  the run package. The UI badge always names the provider.
- **Citation-only copilot** answers from run evidence or says
  "not in evidence."
- **Drawing-region triage** (OpenCV/text layer) is a detection aid only.

## Key figures (from the persisted run package)

| Metric | Value |
|---|---|
| Evidence records | 322 |
| Structure rows | 249 |
| Rows in compared segments | 123 |
| Workbook cells | 52 |
| Real checks | 150 (95 pair + 36 table + 19 workbook) |
| Coverage gaps (not counted as checks) | 1 |
| PASS / FINDING | 138 / 12 |
| Wall time on the 138-page package | 9.7 s (14.3 pages/s) |
| Findings covered by top patterns | 11 of 12 in 3 groups |

Beyond the sample: `scripts/seeded_defect_eval.py` generates 150
complete project variants (120 defect-seeded, 30 clean) and runs each
through the production engine — **100% recall (208/208 planted defects,
9 types incl. spec violations and scanned pages), 100% precision (0
false findings / 590 clean checks)**. The checks generalize because the
scope manifest — not memorized values — drives every comparison.

Findings include: 5 records absent from an anchored counterpart table
(scope-relative absence proofs), 4 declared-count conflicts including a
same-document internal contradiction (declared 11 vs own detail rows
12), 2 chainage candidate conflicts held PENDING_OFFICER_ASSESSMENT, and
1 stated BOQ total off by 2 paise — Minor under the officer-configurable
cap in `r-boq-02.yaml`.

## Money model

All money math runs in integer paise (`money.py`): Decimal→paise with
ROUND_HALF_UP, Indian digit grouping, no float anywhere in the money
path. Every threshold lives in versioned rule config — prototype-owned,
officer-editable, explicitly not NHAI-approved.

## Honest limits

- The remaining coverage gap (completeness checklist, R-COMP-01)
  abstains because no officer checklist exists in the sources —
  reported separately, never counted as a check.
- Spec compliance (R-CODE-01) covers only the clauses codified in
  `config/rules/r-code-01.yaml` — a real check with clause citations,
  not a full IRC/MoRTH corpus.
- Hand-checked control: 28 chainage fields + 51 BOQ cells (79 cells,
  100%). Remaining check outputs share the same deterministic adapter +
  matcher path but are not individually hand-verified.
- Absence proofs are scope-relative: searched anchored segments, not
  the whole document.
- Clause lookup is keyword match over a 20-entry corpus, not semantic
  retrieval.
- OCR is optional (pytesseract + tesseract); when unavailable the
  surface abstains visibly rather than guessing.
