# Formal v12 affected-operation report

Date: 2026-11-28. Only the requested affected operations were attempted.

## Results

| Operation | Native | Bubblewrap | Docker |
|---|---:|---:|---:|
| Git Search pilot | PASS | PASS | PASS |
| Git Search repetitions | 5/5 valid | 5/5 valid | 5/5 valid |
| Git Add pilot attempt 1 | FAIL | FAIL | FAIL |
| Git Add pilot attempt 2 | FAIL | FAIL | FAIL |
| Git Add repetitions | 5/5 valid | 5/5 valid | 5/5 valid |
| Pytest | BLOCKED | BLOCKED | BLOCKED |

Git Search executes `/usr/bin/git grep -n arsb-formal` against a generated repository and validates the matching output. Git Add creates `change.txt` after an initial fixture commit, runs `git add .`, and validates staged/index state; the first two pilot attempts exited 0 with effective cgroup limits and cleanup but failed semantic validation. The final permitted pilot passed in all arms after correcting the index-state check; five repetitions per arm then passed with before/after index-state validation. Both raw failure sets are preserved in their respective experiment directories.

Pytest is explicitly blocked rather than treated as equivalent: available host runtimes report Python 3.12.3, while the pinned Docker image reports Python 3.11.2. Existing pytest 8.3.4 wheels are present, but exact interpreter identity across arms was not proven. No pytest run was performed.

The prior v11 controls remain reusable only for unaffected controls (fresh generated fixture, pinned Docker image, 512 MiB memory, 512 MiB swap, 128 PIDs, one CPU, no network, per-row cgroup readback, cleanup barrier, preserved logs). Prior v11 Git Search/Search/Git Add rows are not reused because their commands or fixture/index conditions differ. I/O is reported as unavailable when `io.stat` exposes no device counters; it is not imputed.

Raw data: `raw.csv`, `summary.csv`, and the preserved JSONL/logs under `../formal-v12-gitsearch-20261128-0142/`, `../formal-v12-gitadd-pilot-20261128-0142/`, and `../formal-v12-gitadd-pilot2-20261128-0142/`.
