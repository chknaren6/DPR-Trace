# Seeded-defect evaluation — adversarial robustness

Generated 2026-12-07 00:01:56 UTC · seed 20261207 · 120 defect-seeded project variants + 30 clean variants, each run end-to-end through `run_configured_validation` (the production engine — manifest hash verification, extraction, matching, checks).

## Headline metrics

| Metric | Value |
| --- | --- |
| Seeded defects planted | 208 |
| Seeded defects detected | 208 |
| **Seeded-defect recall** | **100.0%** |
| Checks on clean variants | 590 |
| Findings on clean variants (false positives) | 0 |
| **Clean-variant precision** | **100.0%** |
| Mean run time (1-page + workbook package) | 36.5 ms |

## Per defect type

| Defect type | Seeded | Detected | Recall |
| --- | --- | --- | --- |
| boq_amount_drift | 20 | 20 | 100% |
| boq_stated_total_drift | 20 | 20 | 100% |
| chainage_drift | 18 | 18 | 100% |
| cross_doc_count_conflict | 23 | 23 | 100% |
| declared_count_lie | 22 | 22 | 100% |
| phantom_structure | 23 | 23 | 100% |
| scanned_page | 21 | 21 | 100% |
| span_conflict | 25 | 25 | 100% |
| spec_violation | 16 | 16 | 100% |
| structure_omission | 20 | 20 | 100% |

No missed defects — every planted error produced a cited finding.
