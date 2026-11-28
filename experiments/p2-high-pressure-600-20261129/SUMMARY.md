# P2 high-pressure bounded batch summary — 2026-11-29

Deadline-constrained batch. No experiments were started after the requested stop window. All run directories below contain raw `condition.json`, `parent_envelope.json`, `results.jsonl`, cleanup metadata, stderr/stdout, cgroup samples, OOM events, PSI, queue timing, and replay outputs where available.

## Exact fixed arm count: 3 valid runs

1. Existing candidate: `experiments/v13-multitrace-fixed-512-pressure/`
2. `experiments/p2-high-pressure-600-20261129/fixed_concurrency-2/`
3. `experiments/p2-high-pressure-600-20261129/fixed_concurrency-3/`

Each has the original two-task condition: Dask then GitHub3; 512 MiB worker caps; 600 MiB parent `MemoryMax`; parent and worker zero swap; worker CPU `100000 100000`; worker PIDs 32; parent TasksMax 80; pinned image; official replay; speed 50; base 100 MiB; project-owned cgroup and output. Each has exactly two task rows and both workers exited 137 with no replay output, as expected for parent OOM pressure. Parent samples record OOM events and `oom_kill` (existing: oom=3/oom_kill=2; run 2: oom=4/oom_kill=2; run 3: oom=2/oom_kill=2). Initial live child ancestry and actual child limits were verified in every task. Host MemAvailable remained above 8 GiB. No allocation latency is reported for killed workers.

## Exact memory-admission arm count: 3 valid runs

- `experiments/p2-high-pressure-600-20261129/memory_admission-1/`
- `experiments/p2-high-pressure-600-20261129/memory_admission-2/`
- `experiments/p2-high-pressure-600-20261129/memory_admission-3/`

Each has exactly two task rows, both workers exited 0, and both `dask.json` and `github3.json` are present. Full-cap admission serialized the workers under the 600 MiB budget. Makespans were 4.787 s, 4.807 s, and 4.798 s; successful throughput was 0.418, 0.416, and 0.417 tasks/s. Dask queue times were approximately 0.001 s and GitHub3 queue times approximately 2.384–2.390 s. Worker limits were verified in 7 live samples per task: worker memory max 512 MiB, swap max 0, CPU max `100000 100000`, PIDs max 32. Parent memory max was 600 MiB, swap max 0, TasksMax 80. Parent OOM counters remained zero. Replay allocation latency is present in each output; Dask p99 was 56.71–58.72 ms, GitHub3 p99 was 68.84–69.83 ms.

## Validity and limitations

The fixed OOM is a valid expected outcome: no output is expected after cgroup parent pressure kills both workers. Each valid run has complete condition metadata, two task rows, live actual child controls, parent controls, and OOM events. The admission runs are valid successful controls under the same traces/limits; they are intentionally serialized by full-cap reservation and therefore do not reproduce fixed overcommit. PSI is retained as diagnostic telemetry and was not used as an admission trigger. These are bounded single-repetition batches, not statistical performance estimates. The exact fixed candidate was reused rather than rerun. No other traces, algorithms, P4, kernel, host swap, unrelated service/cgroup, or secret/private mount was touched. Only project-owned experiment cgroups/containers were cleaned by the runner. No push was performed.
