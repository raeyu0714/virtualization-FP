# Dispatcher mechanical probe — not a P4.3 experiment

At 2026-11-29 18:49 +0800, imported the existing `scripts/docker_resource_policy.py` and replaced `_run_one` in-process with a 0.15-second mock (no Docker containers or C++ builds). Submitted four ordered tasks, each with a 4096 MiB declared reservation, to `dispatch` at concurrency 4 and budget 8192 MiB.

Observed under the mock:
- `fixed_concurrency`: launch order 0,1,2,3; observed peak 4.
- `memory_admission`: launch order 0,1,2,3; observed peak 2.

This verifies the dispatch branch behavior in this mechanical probe only. It does not validate an adapter, true cgroup containment, actual work overlap, cache equality, queue times, PSI, OOM, or cleanup. It is not a P4.3 group outcome. Existing C++ runner remains unconnected to `_run_one`; no actual integrated group was launched. The original run's experiment cutoff remains 18:52:31, overall deadline 18:55:31. The prior four-group blocker and `comparison.csv` marking all groups not run are unchanged.
