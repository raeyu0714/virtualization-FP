# P2 — existing offline evidence (2026-11-27 archive)

These files are selected derived exports from the previously supplied sandbox-research-analysis.zip, not original Desktop raw logs. No experiment was executed.

- [Task records](pressure_tasks.csv): 190 deduplicated result rows, 11 experiment groups. Filter record_type=result, exclude sharing arms, deduplicate (experiment, source, record_index). Selected timing, identity, exit status and recorded cap/budget columns; timing rounded to nine decimal places. All 190 recorded successful exits. Expanded decision records are not independent tasks.
- [Task summary](pressure_summary.csv): medians computed from the selected task rows. 60 core-mixed tasks, 120 pressure/high-pressure tasks, 10 recovery tasks.
- [Scaling summary](scale_summary.csv): 15 completed feedback cells (465 recorded successful tasks) and four mixed scaling summaries (150 recorded successful tasks). These are separate descriptive sources; do not add counts across datasets as unique trials. Earlier unsuccessful scale setup records are not represented in this completed-cell extract.
- Archive input SHA-256:
  - analysis/pressure_actions.csv: 40cc3c1b00768e129d107b0e41211021459dacd9cfef6dd97479e426f64ce798
  - analysis/scale_profiles.csv: 4f32bca97fab07b781b820dfdf2eea6a442600f52e68e0b513602eeaae8d8cba

## Reuse decision

Historical pressure/high-pressure fixed, admission, feedback groups each have 20 successful tasks across five repetitions. Do not repeat solely for sample count. The existing core-mixed serial/fixed/admission/feedback groups have 15 successful tasks each. Task medians are not makespan. Caps/budgets are recorded configuration, not proof of effective matching. Working-set pressure values are not observed parent watermarks. Missing metrics remain unavailable.

Before declaring P2 accepted, inspect original Desktop manifests, effective cgroup limits/ancestry, arrival sequence, workload/cache equivalence, full makespan and isolated control, failures, schedule and cleanup logs. Existing formal-pressure-recovery-r3 is recorded in the inventory as bounded explicit release transition; full raw records were not available in this archive and are not published here. R0/R1 matching and same-run live transition evidence remain unverified. Reuse the original experiments if conditions match; only supplement missing or invalid cells. See [P2 remaining work](../../docs/P2_REMAINING.md).
