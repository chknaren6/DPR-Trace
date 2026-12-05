# DPR-Trace

Evidence-linked validation for Detailed Project Report (DPR) appraisal.

DPR-Trace is a local-first prototype for checking selected technical schedule values against DPR reports. Deterministic rules produce check results; officers review candidate conflicts. Every result is tied to versioned source evidence.

## Prototype status

The first validation slice now includes a source-specific adapter for the supplied NH-753B Main Report and Schedule B tables. It extracts digital-text chainage rows from the known table pages, keeps page/row/bounding-box provenance, and runs R-CH-01 using independent structure attributes. Flyover rows are paired only when the attributes are unique in the other document; repeated LVUP identities remain sequence-based candidate matches for officer confirmation.

Validation runs, evidence, findings and officer review events are persisted in a local SQLite ledger. Review events are append-only, and each run can be serialized into the portable JSON package shape. The remaining prototype milestone is wiring this core into the Streamlit review workbench and downloadable JSON/PDF outputs. The adapter is deliberately scoped to the supplied sample layout; it is not a general-purpose DPR parser.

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
