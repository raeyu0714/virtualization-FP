# P2 Resource Management — existing-evidence analysis / scoped closeout

**Decision:** close the historical P2 analysis for the course-project scope and proceed to P4. This is not full matched R0–R4 acceptance. The project owner confirms that the intended original experiments were fair; this publication independently checks the available normalized fields and selected cgroup/decision evidence, not the unavailable full Desktop JSONL, exact arrivals, image/cache and all effective limits.

## Evidence and reproducibility

- Source: previously supplied `sandbox-research-analysis.zip`, `analysis/records.csv` (1,103 rows) SHA-256 `a750b24aa31bd209e83c475803975bdc12a602ad1d8d67425fbf32a4e82ef725`.
- [policy_tasks.csv](policy_tasks.csv): 270 selected normalized task records, 19 experiment groups, five repetitions each. Includes 190 previously published observations plus 80 low-pressure records. All 270 recorded exit/cleanup/inspect codes are zero. Source hashes, row IDs, task IDs, original labels, requested/recorded caps and queue fields retained. Timing rounded to nine decimals; empty cap/swap values retained as empty. This is a selected export, **not original JSONL**.
- Export SHA-256 computed on the source extraction: `7e4a205859724e2c91d1fbcc48f2ed63720904e654232e0cef9f20037fae436b`. [Reproduction script](../../scripts/analyze_p2.py) regenerates the export from the archived normalized CSV and verifies its hash.
- [policy_summary.csv](policy_summary.csv): task median, descriptive task P95, range of five per-round task medians, and recorded queue field statistics. Tasks are not independent runs; no significance tests or unmeasured makespan/throughput are inferred.
- [feedback_decisions.csv](feedback_decisions.csv): unique decision payloads extracted from `analysis/pressure_actions.csv` (source SHA-256 `40cc3c1b00768e129d107b0e41211021459dacd9cfef6dd97479e426f64ce798`). Counts do not multiply the result × decision cross product.

## Recorded resource comparability

| Cohort | Repetitions / tasks per run | Recorded budget | Scope |
| --- | --- | --- | --- |
| Low-pressure R0–R4 and variants | 5 / 2 | 256 MB | R0 cap/swap blank; other arms 128 MB configured cap/swap. Common-parent readback not included. |
| Core mixed serial/fixed/admission/feedback | 5 / 3 | 256 MB | Same recorded 128 MB cap/swap; no parent-envelope extract. |
| Pressure/high-pressure fixed/admission/feedback | 5 / 4 | 512 MB | All six parent envelope records show CPUQuotaPerSecUSec=2s, MemoryMax=536870912, TasksMax=144; same recorded 128 MB child cap/swap fields. |
| Recovery feedback | 5 / 2 | 256 MB | Parent envelope 1 CPU, 256 MiB, 80 tasks; separate cohort. |

The six four-worker parent settings match on the fields above. Active feedback samples with recorded paths confirm 30/30 pressure and 30/30 high-pressure samples under their recorded parent, and 5/5 recovery samples under its parent. This is stronger than a budget label alone but does not independently establish every child/arm's effective settings. The configured Docker swap field is not equivalent to effective cgroup swap.max. Do not mix low, core, recovery or scaling cohorts or use unmatched R0 as a causal speed denominator.

## Measured task outcomes

### Low pressure (two tasks per run, five repetitions)

| Policy | Task median (s) | Task P95 (s) | Success |
| --- | ---: | ---: | ---: |
| Linux Default R0 (cap/swap unavailable) | 0.930 | 1.044 | 10/10 |
| Static Quota R1, r2 | 1.633 | 1.771 | 10/10 |
| Fixed R2 | 1.656 | 1.866 | 10/10 |
| Admission R3 | 1.649 | 1.726 | 10/10 |
| Feedback R4 | 1.861 | 1.877 | 10/10 |

The adaptive feedback r1/r2 medians are 1.863/1.861 s and legacy quota r1 is 1.615 s; retained separately, not pooled. R0 is faster descriptively, but the missing cap/swap/effective-envelope evidence prevents attributing the difference to the policy. R1–R3 have similar observed medians; feedback is slower.

### Four-worker pressure (five repetitions per cell, 20 tasks)

| Policy | Pressure median (s) | Pressure P95 (s) | High-pressure median (s) | High-pressure P95 (s) |
| --- | ---: | ---: | ---: | ---: |
| Fixed | 2.888 | 3.044 | 2.920 | 3.253 |
| Admission | 2.895 | 3.126 | 2.983 | 3.315 |
| Feedback | 3.000 | 3.317 | 2.995 | 3.317 |

120/120 task exits and recorded cleanup/inspect checks successful. Relative to Fixed, Admission's task medians are +0.25% and +2.14%; Feedback's +3.87% and +2.58%. The extracted sample does not demonstrate lower task latency for either policy; no significance or OOM-reduction claim is made.

### Core mixed (five repetitions per cell, 15 tasks)

Serial 1.614 s, Fixed 1.622 s, Admission 1.627 s, Feedback 1.860 s (task medians). Admission is +0.26% and Feedback +14.66% relative to Fixed. These task medians are not batch makespan. The historical separately reported makespan values remain descriptive, not reconstructed by adding concurrent task times.

### Feedback decisions and scaling

61 distinct decision payloads: 22 admits below the low watermark, 20 hysteresis holds, 19 pauses because metrics were unavailable, zero recorded high-pressure-triggered pauses in these selected logs. Maximum sampled active-child memory in pressure/high-pressure feedback is 26,972,160 / 24,133,632 bytes; it is NOT aggregate parent memory.current. Observed median decision latency is approximately 113–325 ms across the four feedback cohorts. A high-pressure transition and recovery cannot be inferred from those decisions. Inventory mentions a separate `formal-pressure-recovery-r3` bounded release transition, but its full raw decision log is not in the archive.

Keep [scale_summary.csv](scale_summary.csv) as separate descriptive evidence: 15 feedback cells, 465 successful task records, and four mixed-scale cells, 150 recorded successes (not additive independent trials). Mixed task median rises from 1.636 s at two workers to 2.280 s at sixteen (+39.3%). The synthetic pressure input is not an observed parent watermark. Different scale budgets and missing isolated matched controls preclude causal slowdown.

## Research decision for P4

- Keep R0 as the original Docker control with actual common parent limits; do not use the old low-pressure R0 timing as a matched reference.
- Carry R3 Admission as the **paper-inspired candidate**, not as a demonstrated winner. R2 Fixed is the strong reference; where a matched strong-baseline check matters, retain it rather than weakening the baseline. R4 is not chosen for the main integrated experiment: it has no observed task-time advantage and lacks a verified live high-pressure recovery in the available logs.
- P4 must measure real batch wall time, successful throughput, failure/OOM, matched isolated/co-located slowdown, shared preparation and CPU/resource costs using identical input/arrival/cache and verified actual parent/child envelopes. Reuse any independently matched existing arms. Do not rerun P2 purely for more samples. If R3 does not help, report the negative result; do not optimize endlessly.
- The historical extraction lacks enough batch timestamps, isolated controls, full CPU/PSI/memory series and exact matched R0/R1 high-pressure rows to claim complete P2 formal acceptance. The tiny recorded queue field is reported as recorded; it is not established as end-to-end queue delay.

No new experiment was run for this analysis. No raw artifact was fabricated, replaced, or deleted.
