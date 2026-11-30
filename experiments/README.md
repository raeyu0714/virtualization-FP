# Experiment archive and evidence index

Historical raw logs, source checkpoints, manifests, invalid runs and generated artifacts remain at their original paths. No archived files have been moved or deleted. Use `../runtime/` for selected executable source and `../results/` for compact final tables.

| Phase | Status | Canonical evidence |
|---|---|---|
| P0 | Trace inventory | [227-trace analysis](agentcgroup-local-analysis-corrected-r1-20261128/REPORT.md) |
| P1 | Bounded baseline | [baseline](../FORMAL_SANDBOX_BASELINE_20261127.md) |
| P2 | High-pressure replay | [closeout](../docs/P2_CLOSEOUT.md) |
| P3 | Small-C trusted sharing | [closeout](../docs/P3_CLOSEOUT.md) |
| P4.2 | C++ and Python feasibility, n=1 | [C++](p4-three-new-rounds-20261129/REPORT.md), [Python](p4-python-complete-20261129/REPORT.md) |
| P4.3 | 20 valid replicated batches | [report](p431-factorial-final-20261129/REPORT.md) |
| P5 | E2E pass, bounded scope | [scoped transfer](p5-authorized-handoff-20261130/REPORT.md), [E2E](p5-e2e-acceptance-20261130/P5_REPORT.md) |
| P6.1 | Five pilots | [report](p61-adaptive-20261130/REPORT.md) |
| P6.2 | Nine workload-mix pilots | [report](p62-generalization-20261130/REPORT.md) |
| P6.3 | Unknown fallback, no feedback trigger | [report](p63-feedback-20261130/REPORT.md) |
| P6.3.1 | Cold-cache underprediction; both arms 1/4 success | [invalid calibration](p631-cache-miss-20261130/REPORT.md), [recovery](p631-recovery-20261130/REPORT.md) |
| P6.4 | Not available at c62f9f0 | No results |

Earlier diagnostic reports and invalid attempts are preserved for traceability. New outputs should use a separate run directory.
