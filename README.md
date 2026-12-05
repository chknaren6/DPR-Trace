# DPR-Trace

Evidence-linked validation for Detailed Project Report (DPR) appraisal.

DPR-Trace is a local-first prototype for checking selected technical schedule values against DPR reports. Deterministic rules produce check results; officers review candidate conflicts. Every result is tied to versioned source evidence.

## Prototype status

The current skeleton supports local PDF inventory, SHA-256 provenance, page text-span and table-candidate inspection, chainage normalization, rule-specific match profiles, an R-CH-01 comparison function, a SQLite schema and portable JSON serialization. The sample-specific table adapters and end-to-end review workflow are the next build stage.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
streamlit run src/dpr_trace/app.py
```

On Windows, activate the environment with `.venv\\Scripts\\activate`.

## Sample data

The NH-753B sample archive is local hackathon material and is excluded from source control. Do not publish or redistribute it or DPR-derived crops/results outside the official submission rules.
