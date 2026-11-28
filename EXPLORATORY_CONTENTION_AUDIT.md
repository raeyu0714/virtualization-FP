# Independent audit — multi-agent approximate contention

- Six conditions were read from raw JSON: 1536 MiB × 3 policies and 768 MiB × 3 policies. Each has exactly three workers (Dask once, GitHub3 twice), all exit 0, and no batch timeout.
- The same systemd parent envelope shape is recorded per condition: 200% CPU quota and TasksMax 96; worker ancestry paths are nested under the recorded parent.
- 1536 MiB runs show parent peaks around 1167 MiB, max/oom counters zero, no PSI memory pressure, and all three workers overlap. This is the resource-sufficient condition.
- 768 MiB Linux Default and fixed-concurrency runs show parent memory capped at 768 MiB, `memory.events.max` deltas 2406/2434 and nonzero memory PSI, while `oom` and `oom_kill` remain zero; all workers still exit 0 and overlap three-way. This is actual reclaim/throttle pressure, not an inferred OOM.
- 768 MiB memory-admission run serializes workers (max overlap 1), has no parent max/PSI events and takes 31.34s versus about 10.9s for direct/fixed. The runner's raw code uses a local concurrency rule; it does not independently prove invocation of the pre-existing P2 admission algorithm. Therefore this row is an exploratory admission-like reservation policy, not a validated P2 algorithm comparison.
- The replay is an approximate real-trace-driven load; prior single-agent fidelity failures remain applicable. No causal architecture or policy benefit claim is made.
