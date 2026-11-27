# Sandbox baseline v12 — affected-operation results

Date: 2026-11-28. This is a bounded microbenchmark closeout, not full matched seven-operation acceptance. No new benchmark was executed for this correction.

## Formal measurements (five repetitions per arm)

| Operation | Arm | Runtime median (ms) | Launcher median (ms) | Cgroup CPU (µs) | Cgroup peak (MiB) | I/O available / unavailable |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| git_search | native | 2.155 | 22.537 | 15255 | 3.39 | 0 / 5 |
| git_search | bwrap | 6.235 | 21.361 | 19235 | 3.71 | 0 / 5 |
| git_search | docker | 2.231 | 107.002 | 20910 | 7.09 | 0 / 5 |
| git_add | native | 1.850 | 19.809 | 13801 | 1.32 | 5 / 0 |
| git_add | bwrap | 5.821 | 20.500 | 17940 | 2.20 | 5 / 0 |
| git_add | docker | 1.913 | 106.978 | 19883 | 5.98 | 5 / 0 |

All 30 formal rows report exit 0, runner correctness, effective cgroup limit readback and successful cleanup. The summary uses only the two formal JSONL files linked below. The earlier Git Add summary incorrectly included the third successful pilot (six samples per arm); it is corrected to five. Pilot and failed rows remain in raw.csv for provenance and are excluded from statistics.

## Operation validity and remaining limitations

- Git Search: `git grep -n arsb-formal` returns the expected fixture match in all 15 formal records.
- Git Add: the runner commits the initial fixture, creates an untracked change.txt, then times git add. Its post-operation checks require status A  change.txt and cached name change.txt. All 15 formal rows pass the runner checks; individual pre/post index outputs were not serialized, so the raw logs cannot independently reconstruct the index transition. Two failed pilot attempts and the successful third pilot remain historical diagnostics.
- Pytest: blocked in v12, not rerun. Host and container Python versions differ (3.12.3 vs 3.11.2); the revised probe also still compares host output with in-arm output using mismatched token formats. No fair pytest timing claim is made.
- The v12 runner adds an operation selector and a launcher timeout, but FIFO release, cleanup subprocesses and other paths are not fully deadline-bounded. A complete hard timeout/cleanup guarantee is not established; timeout-branch cleanup flags are not independent evidence.
- I/O counts reflect device records containing rbytes=; unavailable values are not imputed. CPU/peak include cgroup wrapper overhead. Launcher latency is not pure namespace initialization; toolchain and host cache differences remain potential confounders.

## Disposition of v11

Retain v11 build, run, git_status and file-walk search as historical descriptive measurements of their original fixtures, not as a matched v12 workload. The v12 search alias now duplicates git_search and was not measured separately. Supersede v11 Git Search (git init) and Git Add (no-op). Exclude pytest from fair cross-runtime performance comparisons. See the [baseline closeout](../../FORMAL_SANDBOX_BASELINE_20261127.md).

## Evidence

- [Git Search formal JSONL](../formal-v12-gitsearch-20261128-0142/results.jsonl)
- [Git Add formal JSONL](../formal-v12-gitadd-final-20261128-0142/results.jsonl)
- [All retained comparison records](raw.csv) (includes diagnostic pilots)
- [Corrected formal-only summary](summary.csv)
- [Git Add pilot 1](../formal-v12-gitadd-pilot-20261128-0142/results.jsonl), [pilot 2](../formal-v12-gitadd-pilot2-20261128-0142/results.jsonl), [pilot 3](../formal-v12-gitadd-pilot3-20261128-0142/results.jsonl)

P1 is closed for current project scope with the stated limitations; the next research phase is P3 shared compiler-cache validation. Full matched baseline acceptance remains incomplete.
