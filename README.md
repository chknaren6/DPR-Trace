# DPR-Trace

Evidence-linked validation for Detailed Project Report (DPR) appraisal.

DPR-Trace is a local-first prototype for checking selected technical schedule values against DPR reports. Deterministic rules produce check results; officers review candidate conflicts. Every result is tied to versioned source evidence.

## Prototype status

The first validation slice now includes a source-specific adapter for the supplied NH-753B Main Report and Schedule B tables. It extracts digital-text chainage rows from the known table pages, keeps page/row/bounding-box provenance, and runs R-CH-01 using independent structure attributes. Flyover rows are paired only when the attributes are unique in the other document; repeated LVUP identities remain sequence-based candidate matches for officer confirmation.

Validation runs, evidence, findings and officer review events are persisted in a local SQLite ledger. Review events are append-only. The Streamlit workbench shows coverage, extracted rows, side-by-side cited crops and a review form; it exports a portable JSON package and human-readable PDF. The adapter is deliberately scoped to the supplied sample layout; it is not a general-purpose DPR parser.

Recent run records can be reopened from the local ledger. PDF bytes are not stored; the reviewer uploads the same source versions again to view crops, and matching is checked by SHA-256.

The run records the checks it did not perform: BOQ arithmetic (no BOQ workbook in the selected run), completeness (no source-defined checklist loaded), and code compliance (no exact clause text and version loaded; verdict abstained). These appear as `NOT_ASSESSED` coverage results, not findings.

Severity is separate from impact type and is tied to `severity-policy-v1.0`. Chainage conflicts remain `PENDING_OFFICER_ASSESSMENT`; this prototype does not infer approval impact from a distance threshold.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
streamlit run src/dpr_trace/app.py
```

On Windows, activate the environment with `.venv\\Scripts\\activate`.

## Local Docker run

```bash
docker compose up --build
```

Open `http://127.0.0.1:8501`. The browser port is loopback-only. The SQLite review ledger persists in the `dpr-trace-state` Docker volume; PDF bytes stay in the upload request and are not stored by the app. The Docker build context excludes sample archives, PDFs, spreadsheets, extracted data, and local planning documents. This is a local demo deployment, not a production NHAI integration. `docker compose down -v` deletes the local review ledger.

## Sample data

The NH-753B sample archive is local hackathon material and is excluded from source control. Do not publish or redistribute it or DPR-derived crops/results outside the official submission rules.

The downloaded outer ZIP contains nested ZIPs. To extract only the two input PDFs used by this adapter (without unpacking the large alignment archive), run:

```bash
python scripts/prepare_sample.py "/path/to/NH753B Sagbara Netrang.zip"
```

Then upload `sample_data/private/NH 753B Draft DPR (Main Report)-R1.pdf` and `sample_data/private/Schedule B (NH-753B).pdf` in the app. The output directory is excluded from Git and Docker build context.
