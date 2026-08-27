# Evaluation Report — detection vs injected anomalies

Ground-truth injections evaluated: **27**  ·  Micro precision **71%**  ·  Micro recall **100%**

## Recall by injected anomaly type

| Injected type | Detected | Recall |
|---|---|---|
| admin_cap | 1/1 | 100% |
| amount_mismatch | 1/1 | 100% |
| benford | 1/1 | 100% |
| budget_overrun | 3/3 | 100% |
| collusion | 3/3 | 100% |
| dup_invoice_exact | 3/3 | 100% |
| dup_invoice_renumbered | 2/2 | 100% |
| iforest_outlier | 1/1 | 100% |
| ineligible | 2/2 | 100% |
| late_submission | 1/1 | 100% |
| missing_invoice | 1/1 | 100% |
| no_bid | 1/1 | 100% |
| outside_period | 1/1 | 100% |
| round_numbers | 1/1 | 100% |
| split_purchase | 2/2 | 100% |
| threshold_shave | 3/3 | 100% |

## Precision by detector (flag-level)

| Detector | TP | FP | Precision |
|---|---|---|---|
| R1 | 3 | 0 | 100% |
| R10 | 1 | 0 | 100% |
| R2 | 2 | 0 | 100% |
| R3 | 1 | 0 | 100% |
| R4 | 1 | 0 | 100% |
| R5 | 1 | 0 | 100% |
| R7 | 1 | 0 | 100% |
| R8 | 1 | 0 | 100% |
| R9 | 3 | 0 | 100% |
| benford | 1 | 0 | 100% |
| duplicate_invoices | 5 | 1 | 83% — e.g. PRJ-0121 2025Q2 |
| isolation_forest | 5 | 1 | 83% — e.g. PRJ-0121 2025Q2 |
| round_numbers | 1 | 0 | 100% |
| split_or_shave | 5 | 12 | 29% — e.g. PRJ-0102 2025Q1, PRJ-0106 2025Q1, PRJ-0144 2025Q1, PRJ-0108 2025Q2 |
| vendor_collusion | 3 | 0 | 100% |

## Missed injections

- none

## OCR capability

Scanned receipts parsed with ≥0.6 confidence: **4/4**

## Notes

- Unsupervised detectors (Isolation Forest, Benford, round-number, vendor concentration) are expected to trade precision for coverage; they are capped in the risk score and marked as statistical signals in every explanation.
- False positives listed above are counted against synthetic ground truth only; some may still be legitimately review-worthy patterns that arose by chance in generated data.