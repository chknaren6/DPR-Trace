# Demo plan — NHAI Hackathon 8.0 submission

Local planning doc (gitignored). All numbers come from
`scripts/print_run_stats.py` — re-run it before recording so every line
matches the persisted package. Current sample run:
`run_15baaff629fa48f5bb07690ed34e5022`
(145 real checks + 2 coverage gaps = 147 results; 133 PASS, 12 findings).

## Setup (before recording)

- `cp .env.example .env`, set `GEMINI_API_KEY` + `LLM_PROVIDER=gemini`
  for live LLM narration — or leave unset and demo the deterministic
  layer honestly (badge says so either way).
- `streamlit run src/dpr_trace/app.py` from the repo root.
- Browser at 125% zoom, dark or light — pick one and stay.
- 5 screenshots per `submission_assets/README.md`.

## 3:45 script (aim ~225 s)

1. **(0:00–0:20) Provenance** — Overview top: source hashes shown per
   file. Line: "Every file is hashed; every result cites a page, bbox and
   rule version."
2. **(0:20–0:45) Reconciliation** — open the reconciliation expander.
   Line: "319 evidence records → 123 rows in compared segments →
   145 checks + 2 coverage gaps = 147 results. The two gaps abstain —
   no clause text or checklist in sources; we count them separately,
   never as checks."
3. **(0:45–1:20) Deviation Intelligence** — Executive brief: "3 systemic
   patterns cover 11 of 12 findings." Show pattern cards + fix-order
   table. Open one **Fix preview**: both governing options shown, tool
   never picks. Point at the narration badge — if Gemini key is set it
   reads "LLM narration, verified against evidence"; if not, say "this
   badge is honest — deterministic templates when no key is configured,
   and the verifier rejects any claim not in evidence either way."
4. **(1:20–1:45) Internal contradiction** — Officer review on the
   declared-count finding: "the report declares 11, its own detail rows
   list 12" — 3-way card, crops included.
5. **(1:45–2:05) BOQ paise** — finding card: "stated total off by
   2 paise — Minor, inside the officer-configurable cap in
   `r-boq-02.yaml`. All money in integer paise; no float."
6. **(2:05–2:30) Copilot** — ask "What is the declared count conflict?"
   With a key set, the LLM answers from retrieved evidence: both the
   declared total and the detail-row count appear side by side, each
   with its citation chip — it never picks one. Line: "Retrieval is
   deterministic; the model only rephrases and the verifier checks it —
   say 'not in evidence' rather than guessing."
7. **(2:30–3:00) LLM proof (30 s)** — sidebar LLM status card: provider,
   model, key, mode. Click **Test LLM** → three boxes: raw LLM output,
   verified output, blocked claims. Back in Deviation Intelligence flip
   the **Verified / Raw LLM output** toggle. Line: "The LLM never
   decides — it rephrases computed results, and the verifier strips any
   claim that is not in evidence: invented chainages, invented finding
   IDs, verdict language. If the key were absent this card would say
   deterministic and why — no silent fallback."
8. **(3:00–3:25) Drawing triage + OCR** — OpenCV region boxes on the GAD
   page; if `DPR_TRACE_TESSERACT_CMD` is set, run one real OCR read and
   show the LOW/provisional gate. If tesseract is absent, skip this
   surface entirely — do not demo an abstention.
9. **(3:25–3:45) Export + Portfolio** — proof-pack ZIP (review_package.json
   + run_stats.json + counts.md: "every number in this demo regenerates
   from it") then Portfolio tab: "same code, different manifest —
   generalization check, not a second real project."

## If the app crashes mid-demo

- Restart: `uvicorn dpr_trace.server:app` (console) or
  `streamlit run src/dpr_trace/app.py` (legacy) — runs persist in
  `.dpr_trace/dpr_trace.sqlite`; pick the same run in the selector.
- Worst case: narrate from the proof-pack `counts.md` + the 5
  screenshots. Never re-type numbers — read them off the stats file.
