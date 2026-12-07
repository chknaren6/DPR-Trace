# Submission assets — upload these

Captures from the **web console** (`uvicorn dpr_trace.server:app`) on the
sample run `run_cade5bd0074743e68cc0e48856b9aae6` (NH-753B: Main Report +
Schedule B + workbook — 150 checks, 138 PASS, 12 findings). PNG/ZIP/MP4
outputs are gitignored — DPR-derived material stays local per the
Hackathon material-use restriction.

## Screenshots (captured via headless Chrome)

1. `01_overview.png` — Dashboard: validation verdict, KPIs, findings
   board with an expanded finding (cited crops + drafted observation).
2. `02_deviation_intelligence.png` — Executive brief (verified LLM
   narration), systemic pattern cards, findings-per-document bars.
3. `03_internal_conflict.png` — Officer review deep-linked to the PUP
   declared-count finding (`#/findings?id=finding_9df5…`): declared 11
   vs own detail rows 12, evidence cards.
4. `04_boq_paise.png` — Officer review deep-linked to the BOQ stated-
   total finding (`#/findings?id=finding_d7d6…`): 2-paise trail.
5. `05_copilot_citations.png` — Copilot answer (`#/copilot?q=…`) with
   verified narration badge and citation chips.
6. `06_methodology.png` — Methodology & data page: pipeline, rule
   catalog, coverage, run analytics.

Regenerate:

```bash
CHROME="google-chrome --headless --disable-gpu --no-sandbox --hide-scrollbars --virtual-time-budget=15000"
$CHROME --window-size=1500,1150 --screenshot=01_overview.png "http://127.0.0.1:8000/#/dashboard"
$CHROME --window-size=1500,1250 --screenshot=02_deviation_intelligence.png "http://127.0.0.1:8000/#/deviation"
$CHROME --window-size=1500,1100 --screenshot=03_internal_conflict.png "http://127.0.0.1:8000/#/findings?id=finding_9df584bcfcf24371a7a0284d8830934b"
$CHROME --window-size=1500,1100 --screenshot=04_boq_paise.png "http://127.0.0.1:8000/#/findings?id=finding_d7d657016f1c4803b16fa2b4e88dbc25"
$CHROME --window-size=1500,1100 --screenshot=05_copilot_citations.png "http://127.0.0.1:8000/#/copilot?q=What%20is%20the%20BOQ%20stated-total%20error%3F"
$CHROME --window-size=1500,1400 --screenshot=06_methodology.png "http://127.0.0.1:8000/docs.html"
```

## Video

- `demo.mp4` — ~1:48 real screen capture (CDP screencast) driven by
  `scripts/record_demo.py`: dashboard findings board → internal-
  conflict card → BOQ paise card → deviation intelligence + fix preview
  → copilot citations → methodology → export. Re-record:
  `python scripts/record_demo.py` (console must be running).

## Machine proof

- `dpr_trace_proof_pack.zip` — exported from the live run (Export view
  → "Export demo proof pack"): review_package.json + run_stats.json +
  counts.md. Judges can audit every quoted number from it.

## Numbers to quote in the form

- 150 real checks + 1 coverage gap · 138 PASS · 12 findings · ~10 s on
  the 138-page package (14.3 pages/s)
- Adversarial eval: 150 generated project variants → 100% seeded-defect
  recall (208/208), 100% precision (0 false findings / 590 checks)
- Hand-checked control: 28/28 chainage fields + 51/51 BOQ cells
- 77 unit tests green; ruff clean; Docker deployment
