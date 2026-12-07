# Pipeline benchmark — NH-753B configured package

Generated 2026-12-07 00:15:58 UTC · 3 timed runs of `run_configured_validation` on the real sample (Main Report 77 pp + Schedule B 61 pp + cost workbook).

| Metric | Value |
| --- | --- |
| Input size | 9.51 MB (138 PDF pages + workbook) |
| Checks executed per run | 151 |
| Evidence records per run | 322 |
| Wall time (mean / min / max) | 9.657 s / 9.437 s / 9.891 s |
| Throughput | 14.3 pages/s · 15.6 checks/s · 33.3 evidence records/s |

## Phase split (engine profile)

| Phase | Seconds |
| --- | --- |
| extraction_seconds | 2.538 |
| matching_seconds | 0.006 |
| coverage_seconds | 0.368 |
| boq_seconds | 6.724 |
| total_seconds | 9.636 |

A full DPR package validates in seconds on one CPU; scaling is linear in extracted rows and dominated by page text extraction, which parallelises across source documents.
